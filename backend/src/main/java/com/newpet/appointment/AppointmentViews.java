package com.newpet.appointment;

import static com.newpet.core.Data.*;

import com.newpet.auth.Sessions;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Pages;

import org.springframework.stereotype.Component;

import java.time.*;
import java.util.*;

@Component
public class AppointmentViews {
    private static final String PET_SNAPSHOT =
            """
 LEFT JOIN audit_log snap ON snap.store_id=i.store_id AND snap.object_type='appointment_revision'
   AND snap.object_id=CAST(i.appointment_revision_id AS CHAR)
   AND snap.action_key='appointment.pet_snapshot'
 LEFT JOIN JSON_TABLE(COALESCE(snap.new_state, JSON_ARRAY()), '$[*]' COLUMNS(
   pet_id BIGINT UNSIGNED PATH '$.store_pet_id', pet_name VARCHAR(64) PATH '$.pet_name',
   pet_type VARCHAR(16) PATH '$.pet_type', pet_breed VARCHAR(100) PATH '$.pet_breed'))
   AS versioned_pet ON versioned_pet.pet_id=i.store_pet_id
""";
    private final Data db;
    private final Pages pages;
    private final AppointmentExpiry expiry;

    AppointmentViews(Data db, Pages pages, AppointmentExpiry expiry) {
        this.db = db;
        this.pages = pages;
        this.expiry = expiry;
    }

    void capturePets(
            Sessions.Actor actor,
            String store,
            Object customer,
            String revision,
            Object previousRevision,
            String request) {
        boolean staff = "staff".equals(actor.audience());
        var saved =
                db.rows(
                        """
SELECT CAST(i.store_pet_id AS CHAR) store_pet_id,
  COALESCE(owner.pet_name, versioned_pet.pet_name, p.pet_name) pet_name,
  COALESCE(owner.species, versioned_pet.pet_type, p.species) pet_type,
  CASE WHEN owner.owner_pet_id IS NOT NULL THEN COALESCE(owner.breed,p.breed)
       WHEN versioned_pet.pet_id IS NOT NULL THEN versioned_pet.pet_breed ELSE p.breed END pet_breed
FROM appointment_revision_item i JOIN store_pet p ON p.store_id=i.store_id AND p.customer_id=i.customer_id
  AND p.store_pet_id=i.store_pet_id
LEFT JOIN owner_pet owner ON owner.owner_pet_id=p.owner_pet_id
  AND owner.platform_user_id=p.owner_platform_user_id AND owner.platform_user_id=?
"""
                                + PET_SNAPSHOT.replace(
                                        "CAST(i.appointment_revision_id AS CHAR)", "?")
                                + """
WHERE i.store_id=? AND i.customer_id=? AND i.appointment_revision_id=? ORDER BY i.line_no
""",
                        staff ? null : actor.user(),
                        previousRevision == null ? null : previousRevision.toString(),
                        store,
                        customer,
                        revision);
        db.write(
                """
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,new_state,related_request_id,audit_created_at)
VALUES(?,?,?,'appointment.pet_snapshot','appointment_revision',?,?,?,UTC_TIMESTAMP(3))
""",
                store,
                staff ? ("merchant_owner".equals(actor.role()) ? "owner" : "staff") : "customer",
                staff ? actor.staff() : actor.user(),
                revision,
                db.encode(saved),
                request);
    }

    private List<Map<String, Object>> items(
            Object store, Object customer, Object revision, String projection) {
        boolean staff = projection.startsWith("staff");
        boolean labeled = Set.of("staffDetail", "staffSummary").contains(projection);
        String id = staff ? "p.store_pet_id" : "p.owner_pet_id";
        String extra = labeled ? ",COALESCE(versioned_pet.pet_name,p.pet_name) pet_name" : "";
        if (projection.equals("staffDetail"))
            extra +=
                    ",COALESCE(versioned_pet.pet_type,p.species) pet_type,IF(versioned_pet.pet_id"
                        + " IS NULL,p.breed,versioned_pet.pet_breed) pet_breed";
        var lines =
                db.rows(
                        """
SELECT CAST(%s AS CHAR) pet_id,CAST(i.service_item_id AS CHAR) service_item_id
"""
                                        .formatted(id)
                                + extra
                                + """
 FROM appointment_revision_item i JOIN store_pet p ON p.store_pet_id=i.store_pet_id
  AND p.customer_id=i.customer_id AND p.store_id=i.store_id
"""
                                + (labeled ? PET_SNAPSHOT : "")
                                + """
WHERE i.store_id=? AND i.customer_id=? AND i.appointment_revision_id=? ORDER BY i.line_no
""",
                        store,
                        customer,
                        revision);
        for (var line : lines)
            if (line.get("service_item_id") == null) line.remove("service_item_id");
        return lines;
    }

    public Map<String, Object> detail(String store, String id, String user, String projection) {
        String sql =
                """
SELECT CAST(a.appointment_id AS CHAR) appointment_id,CAST(a.store_id AS CHAR) store_id,
  CAST(a.customer_id AS CHAR) customer_id,a.appointment_type,a.appointment_status,
  CAST(a.appointment_version AS CHAR) appointment_version,a.requested_start_at,a.confirmed_start_at,
  a.expected_checkout_at boarding_checkout_at,a.special_request,c.customer_name,c.customer_contact_mobile,
  c.customer_contact_wechat FROM appointment a JOIN store_customer c ON c.store_id=a.store_id
  AND c.customer_id=a.customer_id WHERE a.store_id=? AND a.appointment_id=?
""";
        var row =
                user == null
                        ? db.one(sql, store, id)
                        : db.one(
                                sql + " AND c.platform_user_id=? AND c.binding_state='bound'",
                                store,
                                id,
                                user);
        var customer = row.get("customer_id");
        var revision =
                db.one(
                        """
SELECT appointment_revision_id id FROM appointment_revision WHERE store_id=? AND customer_id=? AND appointment_id=?
  AND (revision_kind='initial' OR revision_status='accepted')
ORDER BY appointment_revision_id DESC LIMIT 1
""",
                        store,
                        customer,
                        id);
        var revisionId = revision.get("id");
        if (!"boarding".equals(row.get("appointment_type"))) {
            var type =
                    db.one(
                                    """
SELECT COALESCE(service_item_snapshot->>'$.appointment_type',service_item_snapshot->>'$.business_item_category') category
FROM appointment_revision_item WHERE store_id=? AND customer_id=? AND appointment_revision_id=? ORDER BY line_no LIMIT 1
""",
                                    store,
                                    customer,
                                    revisionId)
                            .get("category");
            if (!"wash".equals(type) && !"groom".equals(type))
                throw new Fault(409, "STATE_CONFLICT");
            row.put("appointment_type", type);
        }
        row.put("items", items(store, customer, revisionId, projection));
        row.put("active_proposal", null);
        row.put("store_response_reason", null);
        row.put("appointment_cancel_reason", null);
        String status = row.get("appointment_status").toString();
        if ("pending".equals(status)
                && !Instant.parse(row.get("requested_start_at").toString()).isAfter(db.now())) {
            expiry.closePage(store, List.of(id));
            var current =
                    db.one(
                            "SELECT appointment_status,CAST(appointment_version AS CHAR)"
                                + " appointment_version,confirmed_start_at FROM appointment WHERE"
                                + " store_id=? AND appointment_id=? FOR SHARE",
                            store,
                            id);
            row.putAll(current);
        } else if (Set.of("pending", "confirmed").contains(status)) {
            var proposals =
                    db.rows(
                            """
SELECT CAST(appointment_revision_id AS CHAR) reschedule_proposal_id,initiated_by_type reschedule_proposed_by_actor_type,
    change_deadline_at reschedule_proposal_expires_at,proposed_start_at requested_start_at,proposed_checkout_at boarding_checkout_at
FROM appointment_revision WHERE store_id=? AND customer_id=? AND appointment_id=? AND revision_kind='change'
  AND revision_status='pending' AND change_deadline_at>UTC_TIMESTAMP(3)
""",
                            store,
                            customer,
                            id);
            if (!proposals.isEmpty()) {
                var proposal = proposals.getFirst();
                proposal.put(
                        "items",
                        items(
                                store,
                                customer,
                                proposal.get("reschedule_proposal_id"),
                                projection.startsWith("staff") ? "staffAction" : "summary"));
                proposal.put(
                        "store_response_reason",
                        db
                                .rows(
                                        """
SELECT audit_reason FROM audit_log WHERE store_id=? AND object_type='appointment' AND object_id=?
  AND action_key='appointment.propose' AND new_state->>'$.active_proposal.reschedule_proposal_id'=?
ORDER BY audit_log_id DESC LIMIT 1
""",
                                        store,
                                        id,
                                        proposal.get("reschedule_proposal_id"))
                                .stream()
                                .findFirst()
                                .map(r -> r.get("audit_reason"))
                                .orElse(null));
                row.put("active_proposal", proposal);
                row.put(
                        "appointment_status",
                        "staff".equals(proposal.get("reschedule_proposed_by_actor_type"))
                                ? "awaiting_customer"
                                : "awaiting_store");
            }
        } else if ("cancelled".equals(status)
                && !db.rows(
                                """
SELECT 1 FROM audit_log WHERE store_id=? AND object_type='appointment' AND object_id=?
AND action_key='appointment.mark_no_show' LIMIT 1
""",
                                store,
                                id)
                        .isEmpty()) row.put("appointment_cancel_reason", "no_show");
        if ("rejected".equals(status))
            row.put(
                    "store_response_reason",
                    db
                            .rows(
                                    """
SELECT audit_reason FROM audit_log WHERE store_id=? AND object_type='appointment' AND object_id=?
  AND action_key='appointment.reject' ORDER BY audit_log_id DESC LIMIT 1
""",
                                    store,
                                    id)
                            .stream()
                            .findFirst()
                            .map(r -> r.get("audit_reason"))
                            .orElse(null));
        if (!projection.equals("staffDetail")) {
            row.remove("customer_id");
            row.remove("customer_contact_mobile");
            row.remove("customer_contact_wechat");
        }
        if (!Set.of("staffDetail", "staffSummary").contains(projection))
            row.remove("customer_name");
        if (!Set.of("staffDetail", "customerDetail").contains(projection))
            row.remove("special_request");
        return row;
    }

    public Map<String, Object> list(
            Sessions.Actor actor, String view, String day, String type, String cursor, int limit) {
        if (!Set.of("pending", "confirmed", "history", "day_slots").contains(view))
            throw Fault.bad();
        if (type != null && !Set.of("wash", "groom", "boarding").contains(type)) throw Fault.bad();
        LocalDate date = day == null ? null : date(day);
        if (view.equals("day_slots") && date == null)
            date = db.now().atZone(Appointments.SHANGHAI).toLocalDate();
        String scope =
                "appointments:"
                        + actor.user()
                        + ":"
                        + actor.store()
                        + ":"
                        + view
                        + ":"
                        + date
                        + ":"
                        + type;
        String filter =
                switch (view) {
                    case "pending" ->
                            "(a.appointment_status='pending' AND"
                                    + " a.requested_start_at>UTC_TIMESTAMP(3) OR"
                                    + " a.appointment_status='confirmed' AND"
                                    + " p.initiated_by_type='customer')";
                    case "confirmed", "day_slots" -> "a.appointment_status='confirmed'";
                    default ->
                            "(a.appointment_status IN"
                                    + " ('cancelled','rejected','completed','expired') OR"
                                    + " a.appointment_status='pending' AND"
                                    + " a.requested_start_at<=UTC_TIMESTAMP(3))";
                };
        String sort =
                view.equals("pending")
                        ? "COALESCE(p.proposed_start_at,a.requested_start_at)"
                        : "COALESCE(a.confirmed_start_at,a.requested_start_at)";
        var args = new ArrayList<Object>();
        args.add(actor.store());
        if (type != null) {
            if (type.equals("boarding")) filter += " AND a.appointment_type='boarding'";
            else {
                filter +=
                        """
 AND ?=(SELECT COALESCE(i.service_item_snapshot->>'$.appointment_type',i.service_item_snapshot->>'$.business_item_category')
   FROM appointment_revision r JOIN appointment_revision_item i ON i.appointment_revision_id=r.appointment_revision_id
   WHERE r.appointment_id=a.appointment_id AND (r.revision_kind='initial' OR r.revision_status='accepted')
   ORDER BY r.appointment_revision_id DESC,i.line_no LIMIT 1)
""";
                args.add(type);
            }
        }
        if (date != null) {
            filter += " AND " + sort + ">=? AND " + sort + "<?";
            args.add(utc(date.atStartOfDay(Appointments.SHANGHAI).toInstant()));
            args.add(utc(date.plusDays(1).atStartOfDay(Appointments.SHANGHAI).toInstant()));
        }
        boolean history = view.equals("history");
        String seek = "";
        if (cursor != null) {
            String[] key = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (key.length != 3) throw Fault.bad();
            LocalDateTime sortTime = utc(instant(key[0]));
            seek =
                    " WHERE sort_time "
                            + (history ? "<" : ">")
                            + " ? OR (sort_time = ? AND (created_at, appointment_id) > (?, CAST(?"
                            + " AS UNSIGNED)))";
            args.add(sortTime);
            args.add(sortTime);
            args.add(utc(instant(key[1])));
            args.add(id(key[2]));
        }
        String sql =
                "WITH filtered AS (SELECT a.appointment_id, a.created_at, a.appointment_status, "
                        + sort
                        + """
                         AS sort_time FROM appointment a LEFT JOIN appointment_revision p
                           ON p.appointment_id=a.appointment_id AND p.revision_kind='change'
                          AND p.revision_status='pending' AND p.change_deadline_at>UTC_TIMESTAMP(3)
                        WHERE a.store_id=? AND
                        """
                        + filter
                        + ") SELECT appointment_id, sort_time, created_at, appointment_status FROM"
                        + " filtered"
                        + seek
                        + " ORDER BY sort_time "
                        + (history ? "DESC" : "ASC")
                        + ", created_at ASC, appointment_id ASC LIMIT ?";
        args.add(limit + 1);
        var ids = db.rows(sql, args.toArray());
        String next = null;
        if (ids.size() > limit) {
            var last = ids.get(limit - 1);
            next =
                    pages.cursor(
                            last.get("sort_time")
                                    + "~"
                                    + last.get("created_at")
                                    + "~"
                                    + last.get("appointment_id"),
                            scope);
        }
        var visible = ids.stream().limit(limit).toList();
        if (visible.isEmpty()) return map("items", List.of(), "next_cursor", null);
        if (history) {
            var due =
                    visible.stream()
                            .filter(row -> "pending".equals(row.get("appointment_status")))
                            .map(row -> row.get("appointment_id"))
                            .toList();
            expiry.closePage(actor.store(), due);
        }
        return map("items", listSummaries(actor.store(), visible, true), "next_cursor", next);
    }

    public Map<String, Object> ownList(String user, String store, String cursor, int limit) {
        db.one("SELECT store_id FROM store WHERE store_id=?", store);
        String scope = "customer-appointments:" + user + ":" + store;
        var args = new ArrayList<Object>(List.of(store, user));
        String condition = "";
        if (cursor != null) {
            String[] position = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (position.length != 2) throw Fault.bad();
            condition = " AND (a.created_at,a.appointment_id)<(?,CAST(? AS UNSIGNED))";
            args.add(utc(instant(position[0])));
            args.add(id(position[1]));
        }
        args.add(limit + 1);
        var rows =
                db.rows(
                        """
SELECT CAST(a.appointment_id AS CHAR) appointment_id,a.created_at,a.appointment_status,a.requested_start_at
FROM appointment a JOIN store_customer c ON c.store_id=a.store_id AND c.customer_id=a.customer_id
WHERE a.store_id=? AND c.platform_user_id=? AND c.binding_state='bound'
"""
                                + condition
                                + " ORDER BY a.created_at DESC,a.appointment_id DESC LIMIT ?",
                        args.toArray());
        if (rows.isEmpty()) return map("items", List.of(), "next_cursor", null);
        var visible = rows.stream().limit(limit).toList();
        expiry.closePage(
                store,
                visible.stream()
                        .filter(row -> row.get("appointment_status").equals("pending"))
                        .map(row -> row.get("appointment_id"))
                        .toList());
        var anchor = visible.getLast();
        String next =
                rows.size() > limit
                        ? pages.cursor(
                                anchor.get("created_at") + "~" + anchor.get("appointment_id"),
                                scope)
                        : null;
        return map("items", listSummaries(store, visible, false), "next_cursor", next);
    }

    private List<Map<String, Object>> listSummaries(
            String store, List<Map<String, Object>> page, boolean staff) {
        var args = new ArrayList<Object>();
        args.add(store);
        page.forEach(row -> args.add(row.get("appointment_id")));
        String markers = String.join(",", Collections.nCopies(page.size(), "?"));
        var rows =
                db.rows(
                        """
SELECT CAST(a.appointment_id AS CHAR) appointment_id,CAST(a.store_id AS CHAR) store_id,c.customer_name,
  a.appointment_type,a.appointment_status,CAST(a.appointment_version AS CHAR) appointment_version,
  a.requested_start_at,a.confirmed_start_at,a.expected_checkout_at boarding_checkout_at,
  (SELECT MAX(r.appointment_revision_id) FROM appointment_revision r WHERE r.store_id=a.store_id
    AND r.appointment_id=a.appointment_id AND (r.revision_kind='initial' OR r.revision_status='accepted')) revision_id,
  CAST(p.appointment_revision_id AS CHAR) proposal_id,p.initiated_by_type initiator,p.change_deadline_at deadline,
  p.proposed_start_at proposed_start,p.proposed_checkout_at proposed_checkout,
  (SELECT l.audit_reason FROM audit_log l WHERE l.store_id=a.store_id AND l.object_type='appointment'
    AND l.object_id=CAST(a.appointment_id AS CHAR) AND l.action_key='appointment.reject' ORDER BY l.audit_log_id DESC LIMIT 1) store_response_reason,
  (SELECT l.audit_reason FROM audit_log l WHERE l.store_id=a.store_id AND l.object_type='appointment'
    AND l.object_id=CAST(a.appointment_id AS CHAR) AND l.action_key='appointment.propose'
    AND l.new_state->>'$.active_proposal.reschedule_proposal_id'=CAST(p.appointment_revision_id AS CHAR)
    ORDER BY l.audit_log_id DESC LIMIT 1) proposal_reason,
  CASE WHEN a.appointment_status='cancelled' AND EXISTS(SELECT 1 FROM audit_log l WHERE l.store_id=a.store_id
    AND l.object_type='appointment' AND l.object_id=CAST(a.appointment_id AS CHAR) AND l.action_key='appointment.mark_no_show')
    THEN 'no_show' END appointment_cancel_reason
FROM appointment a JOIN store_customer c ON c.store_id=a.store_id AND c.customer_id=a.customer_id
LEFT JOIN appointment_revision p ON p.store_id=a.store_id AND p.appointment_id=a.appointment_id
  AND a.appointment_status IN ('pending','confirmed') AND p.revision_kind='change'
  AND p.revision_status='pending' AND p.change_deadline_at>UTC_TIMESTAMP(3)
WHERE a.store_id=? AND a.appointment_id IN (
"""
                                + markers
                                + ")",
                        args.toArray());
        var revisions = new ArrayList<Object>();
        revisions.add(store);
        for (var row : rows) {
            revisions.add(row.get("revision_id"));
            if (row.get("proposal_id") != null) revisions.add(row.get("proposal_id"));
        }
        var lines =
                db.rows(
                        """
SELECT CAST(i.appointment_revision_id AS CHAR) revision_id,CAST(%s AS CHAR) pet_id%s,
  CAST(i.service_item_id AS CHAR) service_item_id,
  COALESCE(i.service_item_snapshot->>'$.appointment_type',i.service_item_snapshot->>'$.business_item_category') category
FROM appointment_revision_item i JOIN store_pet p ON p.store_id=i.store_id AND p.customer_id=i.customer_id
  AND p.store_pet_id=i.store_pet_id
"""
                                        .formatted(
                                                staff ? "p.store_pet_id" : "p.owner_pet_id",
                                                staff
                                                        ? ",COALESCE(versioned_pet.pet_name,p.pet_name)"
                                                              + " pet_name"
                                                        : "")
                                + (staff ? PET_SNAPSHOT : "")
                                + " WHERE i.store_id=? AND i.appointment_revision_id IN ("
                                + String.join(",", Collections.nCopies(revisions.size() - 1, "?"))
                                + ") ORDER BY i.appointment_revision_id,i.line_no",
                        revisions.toArray());
        var byRevision = new HashMap<String, List<Map<String, Object>>>();
        var categories = new HashMap<String, String>();
        for (var line : lines) {
            String rev = (String) line.remove("revision_id");
            var category = (String) line.remove("category");
            if (category != null) categories.putIfAbsent(rev, category);
            if (line.get("service_item_id") == null) line.remove("service_item_id");
            if (!staff) line.remove("pet_name");
            byRevision.computeIfAbsent(rev, k -> new ArrayList<>()).add(line);
        }
        var byId = new HashMap<String, Map<String, Object>>();
        for (var row : rows) {
            String rev = row.remove("revision_id").toString();
            if (!"boarding".equals(row.get("appointment_type"))) {
                String category = categories.get(rev);
                if (!"wash".equals(category) && !"groom".equals(category))
                    throw new Fault(409, "STATE_CONFLICT");
                row.put("appointment_type", category);
            }
            row.put("items", byRevision.getOrDefault(rev, List.of()));
            var proposal = row.remove("proposal_id");
            var detail =
                    map(
                            "reschedule_proposal_id",
                            proposal,
                            "reschedule_proposed_by_actor_type",
                            row.remove("initiator"),
                            "reschedule_proposal_expires_at",
                            row.remove("deadline"),
                            "requested_start_at",
                            row.remove("proposed_start"),
                            "boarding_checkout_at",
                            row.remove("proposed_checkout"),
                            "store_response_reason",
                            row.remove("proposal_reason"));
            if (proposal != null) {
                detail.put(
                        "items",
                        byRevision.getOrDefault(proposal, List.of()).stream()
                                .map(
                                        line -> {
                                            var item = new LinkedHashMap<>(line);
                                            item.remove("pet_name");
                                            return item;
                                        })
                                .toList());
                row.put(
                        "appointment_status",
                        "staff".equals(detail.get("reschedule_proposed_by_actor_type"))
                                ? "awaiting_customer"
                                : "awaiting_store");
            }
            row.put("active_proposal", proposal == null ? null : detail);
            if (!staff) row.remove("customer_name");
            byId.put((String) row.get("appointment_id"), row);
        }
        return page.stream().map(row -> byId.get(row.get("appointment_id").toString())).toList();
    }
}
