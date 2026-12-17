package com.newpet.appointment;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Secrets;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import com.newpet.service.AppointmentOrderLines;

import org.springframework.stereotype.Component;

import java.time.*;
import java.util.*;

@Component
public class AppointmentActions {
    private final Data db;
    private final Writes writes;
    private final Appointments policy;
    private final AppointmentViews views;
    private final AppointmentExpiry expiry;
    private final Secrets secrets;
    private final AppointmentOrderLines orderLines;

    AppointmentActions(
            Data db,
            Writes writes,
            Appointments policy,
            AppointmentViews views,
            AppointmentExpiry expiry,
            Secrets secrets,
            AppointmentOrderLines orderLines) {
        this.orderLines = orderLines;
        this.db = db;
        this.writes = writes;
        this.policy = policy;
        this.views = views;
        this.expiry = expiry;
        this.secrets = secrets;
    }

    private boolean customer(Actor actor) {
        return actor.audience().equals("customer");
    }

    private Map<String, Object> current(Actor actor, String store, String appt) {
        String query =
                """
SELECT a.customer_id,a.appointment_type,a.appointment_status,CAST(a.appointment_version AS CHAR) appointment_version,
  a.requested_start_at,a.confirmed_start_at,a.expected_checkout_at
FROM appointment a JOIN store_customer c ON c.store_id=a.store_id AND c.customer_id=a.customer_id
WHERE a.store_id=? AND a.appointment_id=?
""";
        if (customer(actor))
            return db.one(
                    query
                            + " AND c.platform_user_id=? AND c.binding_state='bound' FOR UPDATE OF"
                            + " a FOR SHARE OF c",
                    store,
                    appt,
                    actor.user());
        return db.one(query + " FOR UPDATE OF a FOR SHARE OF c", store, appt);
    }

    private Instant time(Map<String, Object> row, String field) {
        return row.get(field) == null ? null : Instant.parse(row.get(field).toString());
    }

    private void versioned(Map<String, Object> appt, String version) {
        if (!version.equals(appt.get("appointment_version")))
            throw new Fault(409, "VERSION_CONFLICT");
        String status = appt.get("appointment_status").toString();
        if (!(status.equals("confirmed")
                || (status.equals("pending")
                        && time(appt, "requested_start_at").isAfter(db.now()))))
            throw new Fault(409, "STATE_CONFLICT");
    }

    private List<Map<String, Object>> orders(String store, String appt) {
        return db.rows(
                "SELECT CAST(order_id AS CHAR) order_id,order_status,CAST(order_amount_version AS"
                    + " CHAR) order_amount_version FROM consumption_order WHERE store_id=? AND"
                    + " appointment_id=? FOR UPDATE",
                store,
                appt);
    }

    private Map<String, Object> summary(Actor actor, String store, String appt) {
        return views.detail(
                store,
                appt,
                customer(actor) ? actor.user() : null,
                customer(actor) ? "summary" : "staffAction");
    }

    public Map<String, Object> terminate(
            Actor actor,
            String store,
            String appt,
            String mode,
            JsonNode input,
            String key,
            String request) {
        switch (mode) {
            case "reject" -> fields(input, "appointment_version", "store_response_reason");
            case "staff_cancel" ->
                    fields(
                            input,
                            "appointment_version",
                            "audit_reason",
                            "declined_boarding_checks");
            default -> fields(input, "appointment_version", "audit_reason");
        }
        String version = version(input, "appointment_version");
        String reasonField = mode.equals("reject") ? "store_response_reason" : "audit_reason";
        String reason = reason(input, reasonField);
        com.fasterxml.jackson.databind.node.ObjectNode normalized = input.deepCopy();
        normalized.put(reasonField, reason);
        String action = "appointment." + mode;
        var before = current(actor, store, appt);
        return writes.recorded(
                actor,
                store,
                action,
                appt,
                key,
                Writes.CanonicalRequest.withReason(normalized, input, reasonField),
                request,
                reason,
                "appointment",
                before,
                row -> appt,
                () -> {
                    versioned(before, version);
                    boolean pending = "pending".equals(before.get("appointment_status"));
                    if (mode.equals("reject") && !pending) throw new Fault(409, "STATE_CONFLICT");
                    var linked = orders(store, appt);
                    if (mode.equals("mark_no_show")
                            && (pending
                                    || time(before, "confirmed_start_at").isAfter(db.now())
                                    || !linked.isEmpty())) throw new Fault(409, "STATE_CONFLICT");
                    Map<String, Object> declined = declined(input, store, appt, before);
                    if (!linked.isEmpty()) {
                        String order = linked.getFirst().get("order_id").toString();
                        var services =
                                db.rows(
                                        "SELECT CAST(service_record_id AS CHAR)"
                                            + " id,service_internal_status,CAST(service_record_version"
                                            + " AS CHAR) service_record_version FROM service_record"
                                            + " WHERE store_id=? AND order_id=? FOR UPDATE",
                                        store,
                                        order);
                        var settle =
                                db.rows(
                                        "SELECT CAST(settlement_id AS CHAR)"
                                            + " id,settlement_status,is_on_hold,order_hold_released_at"
                                            + " FROM order_settlement WHERE store_id=? AND"
                                            + " order_id=? FOR UPDATE",
                                        store,
                                        order);
                        if (!"open".equals(linked.getFirst().get("order_status"))
                                || services.isEmpty()
                                || services.stream()
                                        .anyMatch(
                                                s ->
                                                        !"not_started"
                                                                .equals(
                                                                        s.get(
                                                                                "service_internal_status")))
                                || settle.isEmpty()
                                || settle.stream()
                                        .anyMatch(
                                                s -> !"pending".equals(s.get("settlement_status")))
                                || !db.rows(
                                                "SELECT 1 FROM payment_record WHERE store_id=? AND"
                                                    + " order_id=? FOR UPDATE",
                                                store,
                                                order)
                                        .isEmpty()
                                || !db.rows(
                                                "SELECT 1 FROM coupon_settlement_lock WHERE"
                                                    + " store_id=? AND order_id=? FOR UPDATE",
                                                store,
                                                order)
                                        .isEmpty()) throw new Fault(409, "STATE_CONFLICT");
                        db.write(
                                "UPDATE service_record SET"
                                    + " service_internal_status='cancelled',service_record_version=service_record_version+1"
                                    + " WHERE store_id=? AND order_id=?",
                                store,
                                order);
                        db.write(
                                """
UPDATE order_settlement SET settlement_status='cancelled',order_hold_released_at=IF(is_on_hold,UTC_TIMESTAMP(3),order_hold_released_at),
  is_on_hold=FALSE WHERE store_id=? AND order_id=?
""",
                                store,
                                order);
                        db.write(
                                "UPDATE consumption_order SET"
                                    + " order_status='cancelled',order_amount_version=order_amount_version+1"
                                    + " WHERE store_id=? AND order_id=?",
                                store,
                                order);
                        auditCascade(
                                actor,
                                store,
                                "consumption_order",
                                order,
                                linked.getFirst(),
                                db.one(
                                        "SELECT order_status,CAST(order_amount_version AS CHAR)"
                                            + " order_amount_version FROM consumption_order WHERE"
                                            + " store_id=? AND order_id=?",
                                        store,
                                        order),
                                request,
                                reason);
                        for (var service : services) {
                            Object id = service.get("id");
                            auditCascade(
                                    actor,
                                    store,
                                    "service_record",
                                    id,
                                    service,
                                    db.one(
                                            "SELECT"
                                                + " service_internal_status,CAST(service_record_version"
                                                + " AS CHAR) service_record_version FROM"
                                                + " service_record WHERE store_id=? AND"
                                                + " service_record_id=?",
                                            store,
                                            id),
                                    request,
                                    reason);
                        }
                        for (var settlement : settle) {
                            Object id = settlement.get("id");
                            auditCascade(
                                    actor,
                                    store,
                                    "order_settlement",
                                    id,
                                    settlement,
                                    db.one(
                                            "SELECT"
                                                + " settlement_status,is_on_hold,order_hold_released_at"
                                                + " FROM order_settlement WHERE store_id=? AND"
                                                + " settlement_id=?",
                                            store,
                                            id),
                                    request,
                                    reason);
                        }
                    }
                    db.write(
                            "UPDATE appointment_revision SET revision_status='withdrawn' WHERE"
                                + " store_id=? AND appointment_id=? AND revision_status='pending'",
                            store,
                            appt);
                    db.write(
                            "UPDATE appointment SET"
                                + " appointment_status=?,appointment_version=appointment_version+1"
                                + " WHERE store_id=? AND appointment_id=?",
                            mode.equals("reject") ? "rejected" : "cancelled",
                            store,
                            appt);
                    if (!declined.isEmpty()) {
                        db.write(
                                """
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,new_state,related_request_id,audit_created_at)
VALUES(?, 'staff',?, 'appointment.declined_boarding','appointment',?,?,?,UTC_TIMESTAMP(3))
""",
                                store,
                                actor.staff(),
                                appt,
                                db.encode(declined),
                                request);
                    }
                    var result = summary(actor, store, appt);
                    if (mode.equals("reject")) result.put("store_response_reason", reason);
                    if (mode.equals("mark_no_show"))
                        result.put("appointment_cancel_reason", "no_show");
                    return result;
                },
                row -> event(store, action, appt, row));
    }

    private void auditCascade(
            Actor actor,
            String store,
            String kind,
            Object id,
            Object before,
            Object after,
            String request,
            String reason) {
        String actorKind =
                customer(actor)
                        ? "customer"
                        : ("merchant_owner".equals(actor.role()) ? "owner" : "staff");
        db.write(
                """
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,
  old_state,new_state,related_request_id,audit_reason,audit_created_at)
VALUES(?,?,?,'appointment.cancel_linked',?,?,?,?,?,?,UTC_TIMESTAMP(3))
""",
                store,
                actorKind,
                customer(actor) ? actor.user() : actor.staff(),
                kind,
                id,
                db.encode(before),
                db.encode(after),
                request,
                reason);
    }

    private Map<String, Object> declined(
            JsonNode input, String store, String appt, Map<String, Object> current) {
        if (!input.has("declined_boarding_checks")) return Map.of();
        var checks = input.path("declined_boarding_checks");
        if (!"boarding".equals(current.get("appointment_type"))
                || !checks.isArray()
                || checks.isEmpty()
                || checks.size() > 20) throw Fault.bad();
        Object revision = revision(store, appt);
        var result = new LinkedHashMap<String, Object>();
        for (var check : checks) {
            fields(
                    check,
                    "pet_id",
                    "boarding_admission_check_status",
                    "boarding_admission_decision",
                    "boarding_admission_notes");
            String pet = version(check, "pet_id"),
                    status = text(check, "boarding_admission_check_status", 32);
            if (!Set.of("no_obvious_issue", "abnormal", "unable_to_check").contains(status)
                    || !"declined".equals(text(check, "boarding_admission_decision", 8))
                    || result.containsKey(pet)) throw Fault.bad();
            String note =
                    check.has("boarding_admission_notes")
                            ? text(check, "boarding_admission_notes", 500)
                            : null;
            if (note == null && !status.equals("no_obvious_issue")) throw Fault.bad();
            db.one(
                    """
SELECT 1 FROM appointment_revision_item i
WHERE i.store_id=? AND i.appointment_revision_id=? AND i.store_pet_id=?
""",
                    store,
                    revision,
                    pet);
            result.put(
                    pet,
                    map(
                            "boarding_admission_check_status",
                            status,
                            "boarding_admission_notes",
                            note,
                            "boarding_admission_decision",
                            "declined"));
        }
        return result;
    }

    private Object revision(String store, String appt) {
        return db.one(
                        """
SELECT appointment_revision_id id FROM appointment_revision WHERE store_id=? AND appointment_id=?
  AND (revision_kind='initial' OR revision_status='accepted') ORDER BY appointment_revision_id DESC LIMIT 1
""",
                        store,
                        appt)
                .get("id");
    }

    private void event(String store, String action, String appt, Map<String, Object> row) {
        writes.event(store, action, appt, row.get("appointment_version").toString());
    }

    static Instant deadline(Instant old, Instant proposal) {
        return (old.isBefore(proposal) ? old : proposal).minus(Duration.ofHours(6));
    }

    static void requireBeforeDeadline(Instant now, Instant cutoff) {
        if (!now.isBefore(cutoff)) throw new Fault(422, "TIME_WINDOW_CLOSED");
    }

    public Map<String, Object> propose(
            Actor actor, String store, String appt, JsonNode input, String key, String request) {
        fields(
                input,
                "appointment_version",
                "requested_start_at",
                "items",
                "boarding_checkout_at",
                "store_response_reason");
        String reason = reason(input, "store_response_reason");
        // Blank OptionalReason encodings all mean absent; only staff can provide actual text.
        if (customer(actor) && reason != null) throw Fault.bad();
        String version = version(input, "appointment_version"), action = "appointment.propose";
        Instant requestedStart = instant(text(input, "requested_start_at", 64));
        Instant requestedCheckout =
                input.has("boarding_checkout_at")
                        ? instant(text(input, "boarding_checkout_at", 64))
                        : null;
        com.fasterxml.jackson.databind.node.ObjectNode normalized = input.deepCopy();
        normalized.put("store_response_reason", reason);
        normalized.put("requested_start_at", requestedStart.toString());
        if (requestedCheckout != null)
            normalized.put("boarding_checkout_at", requestedCheckout.toString());
        var shop = policy.shop(store);
        var before = current(actor, store, appt);
        return writes.recorded(
                actor,
                store,
                action,
                appt,
                key,
                Writes.CanonicalRequest.withReason(normalized, input, "store_response_reason"),
                request,
                reason,
                "appointment",
                before,
                row -> appt,
                () -> {
                    versioned(before, version);
                    boolean boarding = "boarding".equals(before.get("appointment_type"));
                    boolean pending = "pending".equals(before.get("appointment_status"));
                    boolean replaceApplication = pending && customer(actor);
                    Instant
                            original =
                                    time(
                                            before,
                                            pending ? "requested_start_at" : "confirmed_start_at"),
                            start = requestedStart,
                            cutoff = deadline(original, start);
                    requireBeforeDeadline(db.now(), cutoff);
                    if (!boarding && requestedCheckout != null) throw Fault.bad();
                    Instant checkout =
                            requestedCheckout != null
                                    ? requestedCheckout
                                    : time(before, "expected_checkout_at");
                    if (boarding && (checkout == null || !checkout.isAfter(start)))
                        throw new Fault(422, "CHECKOUT_TIME_INVALID");
                    expiry.closeExpiredChange(store, appt);
                    if (!db.rows(
                                    "SELECT 1 FROM appointment_revision WHERE store_id=? AND"
                                            + " appointment_id=? AND revision_kind='change' AND"
                                            + " revision_status='pending'",
                                    store,
                                    appt)
                            .isEmpty()) throw new Fault(409, "STATE_CONFLICT");
                    Object previousRevision = revision(store, appt);
                    var lines = lines(actor, store, before, previousRevision, input);
                    if (pending
                            || !start.equals(original)
                            || lines.stream()
                                    .anyMatch(line -> Boolean.TRUE.equals(line.get("changed"))))
                        policy.bookable(shop, start);
                    db.write(
                            "UPDATE appointment_revision SET revision_status='superseded' WHERE"
                                + " store_id=? AND appointment_id=? AND revision_status='pending'",
                            store,
                            appt);
                    Object person = before.get("customer_id");
                    db.write(
                            """
INSERT INTO appointment_revision(store_id,customer_id,appointment_id,base_appointment_version,revision_kind,revision_status,
  proposed_start_at,proposed_checkout_at,change_deadline_at,initiated_by_type,initiated_by_id,created_at)
VALUES(?,?,?,?,?,'pending',?,?,?,?,?,UTC_TIMESTAMP(3))
""",
                            store,
                            person,
                            appt,
                            version,
                            replaceApplication ? "initial" : "change",
                            utc(start),
                            checkout == null ? null : utc(checkout),
                            replaceApplication ? null : utc(cutoff),
                            customer(actor) ? "customer" : "staff",
                            customer(actor) ? actor.user() : actor.staff());
                    String proposal = db.lastId();
                    int lineNo = 0;
                    for (var line : lines)
                        db.write(
                                """
INSERT INTO appointment_revision_item(store_id,customer_id,appointment_revision_id,line_no,store_pet_id,
  service_item_id,service_item_snapshot) VALUES(?,?,?,?,?,?,?)
""",
                                store,
                                person,
                                proposal,
                                ++lineNo,
                                line.get("store_pet_id"),
                                line.get("service_item_id"),
                                line.get("service_item_snapshot"));
                    views.capturePets(actor, store, person, proposal, previousRevision, request);
                    if (replaceApplication)
                        db.write(
                                """
UPDATE appointment SET requested_start_at=?,expected_checkout_at=?,appointment_version=appointment_version+1
WHERE store_id=? AND appointment_id=?
""",
                                utc(start),
                                checkout == null ? null : utc(checkout),
                                store,
                                appt);
                    else
                        db.write(
                                "UPDATE appointment SET appointment_version=appointment_version+1"
                                        + " WHERE store_id=? AND appointment_id=?",
                                store,
                                appt);
                    var result = summary(actor, store, appt);
                    if (result.get("active_proposal") instanceof Map<?, ?> raw) {
                        @SuppressWarnings("unchecked")
                        var detail = (Map<String, Object>) raw;
                        detail.put("store_response_reason", reason);
                    }
                    return result;
                },
                row -> event(store, action, appt, row));
    }

    private List<Map<String, Object>> lines(
            Actor actor,
            String store,
            Map<String, Object> current,
            Object revision,
            JsonNode input) {
        Object person = current.get("customer_id");
        boolean boarding = "boarding".equals(current.get("appointment_type"));
        var saved =
                db.rows(
                        """
SELECT CAST(i.store_pet_id AS CHAR) store_pet_id,CAST(i.service_item_id AS CHAR) service_item_id,i.service_item_snapshot,
       CAST(p.owner_pet_id AS CHAR) owner_pet_id
FROM appointment_revision_item i JOIN store_pet p ON p.store_id=i.store_id AND p.store_pet_id=i.store_pet_id
WHERE i.store_id=? AND i.customer_id=? AND i.appointment_revision_id=? ORDER BY i.line_no
""",
                        store,
                        person,
                        revision);
        if (!input.has("items")) return saved;
        var requested = input.path("items");
        if (!requested.isArray() || requested.isEmpty() || requested.size() > 20) throw Fault.bad();
        String category =
                boarding
                        ? null
                        : db.decode(saved.getFirst().get("service_item_snapshot"))
                                .path("business_item_category")
                                .asText();
        var owned = new HashSet<String>();
        var next = new ArrayList<Map<String, Object>>();
        for (var row : requested) {
            fields(row, "pet_id", "service_item_id");
            String pet = version(row, "pet_id");
            if (!owned.add(pet) || boarding == row.has("service_item_id")) throw Fault.bad();
            String item = boarding ? null : version(row, "service_item_id");
            var existing =
                    saved.stream()
                            .filter(
                                    line ->
                                            pet.equals(
                                                    line.get(
                                                            customer(actor)
                                                                    ? "owner_pet_id"
                                                                    : "store_pet_id")))
                            .findFirst();
            if (existing.isPresent()
                    && Objects.equals(item, existing.get().get("service_item_id"))) {
                next.add(existing.get());
                continue;
            }
            if (customer(actor)) {
                db.one(
                        "SELECT owner_pet_id FROM owner_pet WHERE platform_user_id=? AND"
                            + " owner_pet_id=? FOR SHARE",
                        actor.user(),
                        pet);
                db.write(
                        """
INSERT INTO store_pet(store_id,customer_id,owner_pet_id,owner_platform_user_id,pet_name,species,breed,created_at)
SELECT ?,?,owner_pet_id,platform_user_id,pet_name,species,breed,UTC_TIMESTAMP(3) FROM owner_pet
WHERE platform_user_id=? AND owner_pet_id=? ON DUPLICATE KEY UPDATE store_pet_id=store_pet_id
""",
                        store,
                        person,
                        actor.user(),
                        pet);
            }
            var local =
                    db.one(
                            """
SELECT CAST(store_pet_id AS CHAR) store_pet_id FROM store_pet
WHERE store_id=? AND customer_id=? AND %s=? AND archived_at IS NULL FOR SHARE
"""
                                    .formatted(customer(actor) ? "owner_pet_id" : "store_pet_id"),
                            store,
                            person,
                            pet);
            String snapshot = null;
            if (!boarding) {
                var source =
                        db.one(
                                """
SELECT service_item_name,business_item_category,CAST(reference_price AS CHAR) reference_price FROM service_item
WHERE store_id=? AND service_item_id=? AND business_item_category=? AND service_item_enabled FOR SHARE
""",
                                store,
                                item,
                                category);
                source.put("appointment_type", category);
                snapshot = db.encode(source);
            }
            next.add(
                    map(
                            "store_pet_id",
                            local.get("store_pet_id"),
                            "service_item_id",
                            item,
                            "service_item_snapshot",
                            snapshot,
                            "changed",
                            true));
        }
        return next;
    }

    public Map<String, Object> decide(
            Actor actor,
            String store,
            String appt,
            String proposal,
            JsonNode input,
            String key,
            String request) {
        fields(input, "appointment_version", "decision");
        String version = version(input, "appointment_version"),
                decision = text(input, "decision", 12),
                who = customer(actor) ? "customer" : "staff";
        if (!Set.of("accept", "reject", "withdraw").contains(decision)) throw Fault.bad();
        var shop = policy.shop(store);
        var before = current(actor, store, appt);
        var row =
                db.one(
                        """
SELECT proposed_start_at,proposed_checkout_at,change_deadline_at,initiated_by_type,revision_status
FROM appointment_revision WHERE store_id=? AND appointment_id=? AND appointment_revision_id=? AND revision_kind='change' FOR UPDATE
""",
                        store,
                        appt,
                        proposal);
        String action = "appointment.decision_" + decision;
        return writes.recorded(
                actor,
                store,
                action,
                appt + "." + proposal,
                key,
                input,
                request,
                null,
                "appointment",
                before,
                result -> appt,
                () -> {
                    versioned(before, version);
                    if (!"pending".equals(row.get("revision_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    if (decision.equals("withdraw") != who.equals(row.get("initiated_by_type")))
                        throw new Fault(403, "ACTION_FORBIDDEN");
                    requireBeforeDeadline(db.now(), time(row, "change_deadline_at"));
                    boolean pending = "pending".equals(before.get("appointment_status"));
                    if (decision.equals("accept")) {
                        Instant start = time(row, "proposed_start_at"),
                                checkout = time(row, "proposed_checkout_at"),
                                original =
                                        time(
                                                before,
                                                pending
                                                        ? "requested_start_at"
                                                        : "confirmed_start_at");
                        if (pending
                                || !start.equals(original)
                                || hasNewLines(store, appt, proposal)) policy.bookable(shop, start);
                        var converted = orders(store, appt);
                        if (!converted.isEmpty()) {
                            if (!"open".equals(converted.getFirst().get("order_status")))
                                throw new Fault(409, "STATE_CONFLICT");
                            orderLines.revise(
                                    actor,
                                    store,
                                    before.get("customer_id"),
                                    converted.getFirst().get("order_id").toString(),
                                    proposal,
                                    request);
                        }
                        db.write(
                                """
UPDATE appointment SET appointment_status='confirmed',confirmed_start_at=?,expected_checkout_at=?,
  appointment_version=appointment_version+1 WHERE store_id=? AND appointment_id=?
""",
                                utc(start),
                                checkout == null ? null : utc(checkout),
                                store,
                                appt);
                    } else {
                        db.write(
                                "UPDATE appointment SET appointment_version=appointment_version+1"
                                        + " WHERE store_id=? AND appointment_id=?",
                                store,
                                appt);
                    }
                    String result =
                            switch (decision) {
                                case "accept" -> "accepted";
                                case "reject" -> "rejected";
                                default -> "withdrawn";
                            };
                    db.write(
                            "UPDATE appointment_revision SET revision_status=? WHERE store_id=? AND"
                                    + " appointment_revision_id=?",
                            result,
                            store,
                            proposal);
                    if (pending && !decision.equals("accept")) expiry.restoreInitial(store, appt);
                    return summary(actor, store, appt);
                },
                result -> event(store, action, appt, result));
    }

    private boolean hasNewLines(String store, String appt, String proposal) {
        return !db.rows(
                        """
SELECT 1 FROM appointment_revision_item n WHERE n.store_id=? AND n.appointment_revision_id=?
  AND NOT EXISTS(SELECT 1 FROM appointment_revision_item o WHERE o.store_id=n.store_id AND o.appointment_revision_id=?
     AND o.store_pet_id=n.store_pet_id AND o.service_item_id<=>n.service_item_id) LIMIT 1
""",
                        store,
                        proposal,
                        revision(store, appt))
                .isEmpty();
    }

    public Map<String, Object> match(Actor actor, JsonNode input) {
        fields(input, "customer_id", "pet_ids", "arrival_at");
        String store = actor.store(), person = version(input, "customer_id");
        Instant arrival = instant(text(input, "arrival_at", 64));
        var pets = input.path("pet_ids");
        if (!pets.isArray() || pets.isEmpty() || pets.size() > 20) throw Fault.bad();
        var unique = new TreeSet<String>();
        for (var pet : pets) {
            if (!pet.isTextual() || !unique.add(id(pet.asText()))) throw Fault.bad();
            db.one(
                    "SELECT store_pet_id FROM store_pet WHERE store_id=? AND customer_id=? AND"
                        + " store_pet_id=? AND archived_at IS NULL",
                    store,
                    person,
                    pet.asText());
        }
        var rows = matchRows(store, person, arrival, unique);
        var items = rows.stream().map(row -> summary(actor, store, row.get("appointment_id").toString())).toList();
        long expires = db.now().plusSeconds(300).getEpochSecond();
        String token = items.isEmpty() ? null : matchToken(actor, person, arrival, unique, expires, rows);
        return map("items", items, "match_token", token);
    }

    public void verifyQuickMatch(Actor actor, String person, SortedSet<String> pets,
                                 String token, boolean differentVisit) {
        Instant now = db.now(), arrival = now;
        long expires = 0;
        if (token != null) {
            var parts = token.split("\\.", 3);
            try {
                if (parts.length != 3) throw new IllegalArgumentException();
                expires = Long.parseLong(parts[0]);
                arrival = Instant.ofEpochMilli(Long.parseLong(parts[1]));
            } catch (IllegalArgumentException e) {
                throw Fault.bad();
            }
            if (expires <= now.getEpochSecond()
                    || !arrival.atZone(Appointments.SHANGHAI).toLocalDate()
                            .equals(now.atZone(Appointments.SHANGHAI).toLocalDate()))
                throw new Fault(409, "STATE_CONFLICT");
        }
        var rows = matchRows(actor.store(), person, arrival, pets);
        if (rows.isEmpty() && token == null) return;
        if (rows.isEmpty() || !differentVisit || !matchToken(actor, person, arrival, pets, expires, rows).equals(token))
            throw new Fault(409, "STATE_CONFLICT");
    }

    private List<Map<String, Object>> matchRows(String store, String person, Instant arrival,
                                                SortedSet<String> unique) {
        var date = arrival.atZone(Appointments.SHANGHAI).toLocalDate();
        var args =
                new ArrayList<Object>(
                        List.of(
                                store,
                                person,
                                utc(date.atStartOfDay(Appointments.SHANGHAI).toInstant()),
                                utc(
                                        date.plusDays(1)
                                                .atStartOfDay(Appointments.SHANGHAI)
                                                .toInstant())));
        args.addAll(unique);
        args.add(utc(arrival));
        return db.rows(
                        """
WITH eligible AS (
  SELECT a.appointment_id,a.appointment_version,a.confirmed_start_at,(SELECT MAX(r.appointment_revision_id) FROM appointment_revision r
    WHERE r.store_id=a.store_id AND r.appointment_id=a.appointment_id AND r.revision_status='accepted') rev
  FROM appointment a WHERE a.store_id=? AND a.customer_id=? AND a.appointment_status='confirmed'
    AND a.confirmed_start_at>=? AND a.confirmed_start_at<?
    AND NOT EXISTS(SELECT 1 FROM consumption_order o WHERE o.store_id=a.store_id
      AND o.appointment_id=a.appointment_id AND o.order_status IN ('cancelled','voided','expired')))
SELECT CAST(e.appointment_id AS CHAR) appointment_id,CAST(e.appointment_version AS CHAR) version FROM eligible e
WHERE EXISTS(SELECT 1 FROM appointment_revision_item i WHERE i.appointment_revision_id=e.rev AND i.store_pet_id IN (
"""
                                + String.join(",", Collections.nCopies(unique.size(), "?"))
                                + ")) ORDER BY"
                                + " ABS(TIMESTAMPDIFF(MICROSECOND,?,e.confirmed_start_at)),e.appointment_id"
                                + " LIMIT 20",
                        args.toArray());
    }

    private String matchToken(Actor actor, String person, Instant arrival, SortedSet<String> unique,
                              long expires, List<Map<String, Object>> rows) {
        String payload =
                actor.store()
                        + "|"
                        + actor.staff()
                        + "|"
                        + person
                        + "|"
                        + arrival
                        + "|"
                        + String.join(",", unique)
                        + "|"
                        + expires
                        + "|"
                        + db.encode(rows);
        return expires + "." + arrival.toEpochMilli() + "." + secrets.tag("quick-appointment-match", payload);
    }
}
