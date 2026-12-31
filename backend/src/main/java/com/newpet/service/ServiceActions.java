package com.newpet.service;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.catalog.BusinessHours;
import com.newpet.core.*;
import com.newpet.order.OrderViews;
import com.newpet.order.SettlementActions;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class ServiceActions {
    private final Data db;
    private final Writes writes;
    private final ServiceRecords records;
    private final OrderViews orders;
    private final SettlementActions settlements;
    private final QuickServiceOrders quickOrders;
    private final Pages pages;

    ServiceActions(Data db, Writes writes, ServiceRecords records, OrderViews orders,
                   SettlementActions settlements, QuickServiceOrders quickOrders, Pages pages) {
        this.db = db;
        this.writes = writes;
        this.records = records;
        this.orders = orders;
        this.settlements = settlements;
        this.quickOrders = quickOrders;
        this.pages = pages;
    }

    private record LockedService(String store, String order, String settlement, Map<String, Object> root,
                                 Map<String, Object> amounts, Map<String, Object> current,
                                 Object appointment, Map<String, Object> appointmentBefore) {}

    private LockedService lock(String store, String service) {
        var link = db.one("""
SELECT CAST(o.order_id AS CHAR) id,CAST(o.appointment_id AS CHAR) appointment_id
FROM service_record r JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
WHERE r.store_id=? AND r.service_record_id=?
""", store, service);
        String order = link.get("id").toString();
        Object appointment = link.get("appointment_id");
        var parent = appointment == null ? Map.<String, Object>of() : db.one("""
SELECT appointment_status,CAST(appointment_version AS CHAR) appointment_version
FROM appointment WHERE store_id=? AND appointment_id=? FOR UPDATE
""", store, appointment);
        var root = settlements.lockOrder(store, order);
        String settlement = settlements.lockWholeSettlement(store, order);
        records.lock(store, service);
        return new LockedService(store, order, settlement, root, orders.staffSettlement(store, order, settlement),
                records.staff(store, service), appointment, parent);
    }

    private static void versionMatches(Map<String, Object> service, String version) {
        if (!version.equals(service.get("service_record_version"))) throw new Fault(409, "VERSION_CONFLICT");
    }

    private static Writes.CanonicalRequest withReason(JsonNode input, String reason) {
        ObjectNode normalized = input.deepCopy();
        normalized.put("audit_reason", reason);
        return Writes.CanonicalRequest.withReason(normalized, input, "audit_reason");
    }

    public enum Transition {
        CANCEL("not_started", "cancelled"),
        INTERRUPT("in_progress", "interrupted"),
        REOPEN("completed", "in_progress");

        private final String from;
        private final String to;

        Transition(String from, String to) {
            this.from = from;
            this.to = to;
        }
    }

    public Map<String, Object> transition(Actor actor, String service, JsonNode input,
                                          String key, String request, Transition action) {
        var state = lock(actor.store(), service);
        if (action == Transition.CANCEL)
            fields(input, "service_record_version", "audit_reason", "final_receivable_amount",
                    "order_amount_version", "pre_service_check_items");
        else fields(input, "service_record_version", "audit_reason", "final_receivable_amount", "order_amount_version");
        String version = version(input, "service_record_version"), reason = reason(input, "audit_reason");
        String amountVersion = input.has("order_amount_version") ? version(input, "order_amount_version") : null;
        var amount = input.has("final_receivable_amount") ? money(input, "final_receivable_amount") : null;
        var check = input.get("pre_service_check_items");
        if (check != null && check.isNull()) throw Fault.bad();
        if (amount != null && (amountVersion == null || action == Transition.REOPEN)) throw Fault.bad();
        var before = transitionAudit(state.current(), state.root(), state.amounts());
        var receipt = writes.recorded(
                actor, state.store(), "service." + action.name().toLowerCase(Locale.ROOT), service,
                key, withReason(input, reason), request, reason, "service_record", before, row -> service,
                () -> {
                    versionMatches(state.current(), version);
                    SettlementActions.checkPending(state.root(), state.amounts());
                    if (amountVersion != null) SettlementActions.checkVersion(state.root(), amountVersion);
                    if (action == Transition.REOPEN && Boolean.TRUE.equals(state.amounts().get("order_on_hold")))
                        throw new Fault(409, "STATE_CONFLICT");
                    settlements.checkNoCouponLock(state.store(), state.settlement());
                    if (!action.from.equals(state.current().get("service_internal_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    if (action == Transition.REOPEN)
                        ActiveCare.enteringProgress(db, state.store(), state.current());
                    if (check != null) ServiceChecks.before(check, state.current().get("service_type").toString(), true);
                    db.write("""
UPDATE service_record SET service_internal_status=?,service_record_version=service_record_version+1,
  start_check=COALESCE(?,start_check),service_completed_at=NULL,service_completed_by=NULL,completion_check=NULL,
  service_summary=IF(?,NULL,service_summary)
WHERE store_id=? AND service_record_id=?
""", action.to, check == null ? null : db.encode(check), action == Transition.REOPEN, state.store(), service);
                    if (action != Transition.REOPEN) {
                        var services = settlements.lockServices(state.store(), state.order());
                        boolean allCancelled = services.stream().allMatch(row -> "cancelled".equals(row.get("service_internal_status")));
                        if (allCancelled) {
                            if (amount != null && amount.signum() != 0) throw new Fault(409, "STATE_CONFLICT");
                            db.write("""
UPDATE order_settlement SET settlement_status='cancelled',final_receivable_amount=0.00,
  order_hold_released_at=IF(is_on_hold,UTC_TIMESTAMP(3),order_hold_released_at),is_on_hold=FALSE
WHERE store_id=? AND order_id=? AND settlement_id=?
""", state.store(), state.order(), state.settlement());
                            db.write("""
UPDATE consumption_order SET order_status='cancelled' WHERE store_id=? AND order_id=?
""", state.store(), state.order());
                            cancelLinkedAppointment(actor, state, request, reason);
                        } else {
                            // Terminal exceptions require the store to confirm this whole order's actual amount.
                            settlements.setFinal(state.store(), state.order(), state.settlement(), amount);
                        }
                    }
                    settlements.advance(state.store(), state.order());
                    return transitionAudit(records.staff(state.store(), service),
                            settlements.lockOrder(state.store(), state.order()),
                            orders.staffSettlement(state.store(), state.order(), state.settlement()));
                }, ignored -> {});
        receipt.keySet().removeAll(Set.of("order_status", "settlement"));
        return ServiceRecords.receipt(receipt);
    }

    private void cancelLinkedAppointment(Actor actor, LockedService state, String request, String reason) {
        if (!"confirmed".equals(state.appointmentBefore().get("appointment_status"))) return;
        String store = state.store();
        Object id = state.appointment();
        var pending = db.rows("""
SELECT CAST(appointment_revision_id AS CHAR) id FROM appointment_revision
WHERE store_id=? AND appointment_id=? AND revision_status='pending' ORDER BY appointment_revision_id FOR UPDATE
""", store, id).stream().map(row -> row.get("id")).toList();
        db.write("""
UPDATE appointment_revision SET revision_status='withdrawn' WHERE store_id=? AND appointment_id=? AND revision_status='pending'
""", store, id);
        db.write("""
UPDATE appointment SET appointment_status='cancelled',appointment_version=appointment_version+1
WHERE store_id=? AND appointment_id=?
""", store, id);
        var versions = db.one("""
SELECT appointment_status,CAST(appointment_version AS CHAR) appointment_version
FROM appointment WHERE store_id=? AND appointment_id=?
""", store, id);
        var before = new LinkedHashMap<>(state.appointmentBefore());
        before.put("pending_revision_ids", pending);
        var after = new LinkedHashMap<>(versions);
        after.put("withdrawn_revision_ids", pending);
        db.write("""
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,
  old_state,new_state,related_request_id,audit_reason,audit_created_at)
VALUES(?,?,?,'appointment.cancel_after_service','appointment',?,?,?,?,?,UTC_TIMESTAMP(3))
""", store, "merchant_owner".equals(actor.role()) ? "owner" : "staff", actor.staff(), id,
                db.encode(before), db.encode(after), request, reason);
    }

    private static Map<String, Object> transitionAudit(Map<String, Object> row, Map<String, Object> order,
                                                       Map<String, Object> amounts) {
        var snapshot = new LinkedHashMap<>(row);
        snapshot.put("order_status", order.get("order_status"));
        snapshot.put("settlement", amounts);
        return snapshot;
    }

    public Map<String, Object> addCare(Actor actor, String service, JsonNode input, String key, String request) {
        var state = lock(actor.store(), service);
        fields(input, "order_amount_version", "service_item_id", "item_original_unit_price");
        String version = version(input, "order_amount_version"), itemId = version(input, "service_item_id");
        var price = positiveMoney(input, "item_original_unit_price");
        return writes.recorded(actor, state.store(), "service.add_care", service, key, input, request,
                null, "consumption_order", orders.detail(state.store(), state.order(), null), row -> state.order(),
                () -> {
                    SettlementActions.checkVersion(state.root(), version);
                    SettlementActions.checkPending(state.root(), state.amounts());
                    if (!"wash_groom".equals(state.root().get("order_type"))
                            || !Set.of("not_started", "in_progress", "completed").contains(state.current().get("service_internal_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    ActiveCare.lockPet(db, state.store(), state.current().get("pet_id"));
                    var item = quickOrders.item(state.store(), itemId);
                    if (!"other".equals(item.get("business_item_category"))) throw Fault.bad();
                    settlements.checkNoCouponLock(state.store(), state.settlement());
                    ActiveCare.addingToWash(db, state.store(), state.current(), itemId);
                    quickOrders.insertLine(state.store(), state.root().get("customer_id"), state.order(),
                            state.current().get("pet_id"), price, item);
                    var original = (BigDecimal) db.one("""
SELECT SUM(item_original_amount) amount FROM consumption_order_item WHERE store_id=? AND order_id=?
""", state.store(), state.order()).get("amount");
                    Object adjustment = state.amounts().get("manual_adjustment_amount");
                    BigDecimal finalAmount = adjustment == null ? null : original.add(new BigDecimal(adjustment.toString()));
                    if (original.precision() > 19 || (finalAmount != null && finalAmount.precision() > 19))
                        throw Fault.bad();
                    db.write("""
UPDATE order_settlement SET original_receivable_amount=?,final_receivable_amount=?
WHERE store_id=? AND order_id=? AND settlement_id=?
""", original, finalAmount, state.store(), state.order(), state.settlement());
                    settlements.advance(state.store(), state.order());
                    return orders.detail(state.store(), state.order(), null);
                }, ignored -> {});
    }

    /** Add/replace only the submitted slots. Saving photos never advances the service or its bill. */
    public Map<String, Object> savePhotos(Actor actor, String service, JsonNode input, String key, String request) {
        fields(input, "service_record_version", "media");
        String version = version(input, "service_record_version"), store = actor.store();
        var photos = ServiceChecks.photos(input.get("media"));
        if (photos.isEmpty()) throw Fault.bad();
        records.lock(store, service);
        var before = records.staff(store, service);
        var receipt = writes.recorded(actor, store, "service.save_photos", service, key, input, request,
                null, "service_record", before, row -> service, () -> before, () -> {
                    versionMatches(before, version);
                    if (!Set.of("not_started", "in_progress", "completed").contains(before.get("service_internal_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    for (var photo : photos) {
                        records.attach(actor,store, service, photo, true);
                    }
                    var changed = records.staff(store, service);
                    if (Objects.equals(before.get("media"), changed.get("media"))) return changed;
                    db.write("UPDATE service_record SET service_record_version=service_record_version+1 WHERE store_id=? AND service_record_id=?",
                            store, service);
                    return records.staff(store, service);
                }, ignored -> {});
        return ServiceRecords.receipt(receipt);
    }

    public Map<String, Object> editResult(Actor actor, String service, JsonNode input, String key, String request) {
        var state = lock(actor.store(), service);
        fields(input, "service_record_version", "service_summary", "media", "audit_reason");
        String version = version(input, "service_record_version"), reason = reason(input, "audit_reason");
        if (input.path("media").isNull()) throw Fault.bad();
        var photos = ServiceChecks.photos(input.get("media"));
        Object summary = input.has("service_summary")
                ? (input.hasNonNull("service_summary") ? text(input, "service_summary", 2500) : null)
                : state.current().get("service_summary");
        var receipt = writes.recorded(actor, state.store(), "service.edit_result", service, key,
                withReason(input, reason), request, reason, "service_record", state.current(), row -> service,
                () -> state.current(), () -> {
                    versionMatches(state.current(), version);
                    if (!"completed".equals(state.current().get("service_internal_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    for (var photo : photos) records.attach(actor,state.store(), service, photo, true);
                    var current = records.staff(state.store(), service);
                    if (Objects.equals(summary, current.get("service_summary"))
                            && Objects.equals(current.get("media"), state.current().get("media"))) return current;
                    db.write("""
UPDATE service_record SET service_summary=?,service_record_version=service_record_version+1
WHERE store_id=? AND service_record_id=?
""", summary, state.store(), service);
                    return records.staff(state.store(), service);
                }, ignored -> {});
        return ServiceRecords.receipt(receipt);
    }

    public Map<String, Object> acknowledge(Actor actor, String store, String service,
                                            JsonNode input, String key, String request) {
        var row = db.one("""
SELECT r.service_internal_status,CAST(r.result_revision AS CHAR) result_revision,
  CAST(r.viewed_result_revision AS CHAR) viewed_result_revision
FROM service_record r JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
JOIN store_customer c ON c.store_id=o.store_id AND c.customer_id=o.customer_id
JOIN store_pet p ON p.store_id=r.store_id AND p.store_pet_id=r.store_pet_id AND p.customer_id=c.customer_id
WHERE r.store_id=? AND r.service_record_id=? AND c.platform_user_id=? AND c.binding_state='bound'
  AND p.owner_platform_user_id=c.platform_user_id FOR UPDATE OF r
""", store, service, actor.user());
        fields(input, "service_result_version");
        String version = version(input, "service_result_version");
        var before = map("acknowledged", true, "viewed_result_revision", row.get("viewed_result_revision"));
        var after = map("acknowledged", true, "viewed_result_revision", version);
        writes.recorded(actor, store, "service.viewed", service, key, input, request, null, "service_record",
                before, result -> service, () -> after, () -> {
                    if (!"completed".equals(row.get("service_internal_status"))) throw new Fault(409, "STATE_CONFLICT");
                    if (!version.equals(row.get("result_revision"))) throw new Fault(409, "VERSION_CONFLICT");
                    if (!Objects.equals(before, after))
                        db.write("UPDATE service_record SET viewed_result_revision=? WHERE store_id=? AND service_record_id=?",
                                version, store, service);
                    return after;
                }, ignored -> {});
        return map("acknowledged", true);
    }

    public Map<String, Object> list(Actor actor, String view, String type, String payment, String status,
                                    String from, String to, String customer, String cursor, int size) {
        if (type != null && !Set.of("wash", "groom", "other").contains(type)) throw Fault.bad();
        if (status != null && !Set.of("not_started", "in_progress", "completed", "cancelled", "interrupted").contains(status))
            throw Fault.bad();
        String store = actor.store(), tab = view == null ? "history" : view;
        boolean recent = tab.equals("history"), live = tab.equals("in_progress");
        var filter = new StringBuilder(switch (tab) {
            case "ready" -> " AND r.service_internal_status='not_started'";
            case "in_progress" -> " AND r.service_internal_status='in_progress'";
            case "pending_settlement" -> """
 AND r.service_internal_status IN ('completed','interrupted') AND o.order_status='open'
 AND EXISTS(SELECT 1 FROM order_settlement s WHERE s.store_id=o.store_id AND s.order_id=o.order_id
      AND s.settlement_status='pending')
""";
            case "history" -> " AND r.service_internal_status IN ('completed','cancelled','interrupted')";
            default -> throw Fault.bad();
        });
        var args = new ArrayList<Object>(List.of(store));
        if (type == null) filter.append(" AND r.service_type IN ('wash','groom')");
        else {
            filter.append(" AND r.service_type=?");
            args.add(type);
        }
        if (status != null) {
            filter.append(" AND r.service_internal_status=?");
            args.add(status);
        }
        if (customer != null) {
            db.one("SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=?", store, id(customer));
            filter.append(" AND o.customer_id=?");
            args.add(customer);
        }
        if (recent && from == null && to == null) {
            var today = db.now().atZone(BusinessHours.ZONE).toLocalDate();
            from = today.minusDays(14).toString();
            to = today.toString();
        }
        OrderViews.dateFilter(filter, args, from, to);
        OrderViews.paymentFilter(filter, args, payment);
        String scope = "staff-services:" + Arrays.asList(store, actor.staff(), actor.role(), tab, type,
                payment, status, from, to, customer);
        String sort = live ? "COALESCE(r.service_started_at,o.created_at)" : "o.created_at";
        if (cursor != null) {
            var position = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (position.length != 2) throw Fault.bad();
            filter.append(" AND (").append(sort).append(",r.service_record_id)")
                    .append(recent ? "<" : ">").append("(?,CAST(? AS UNSIGNED))");
            args.add(utc(instant(position[0])));
            args.add(id(position[1]));
        }
        args.add(size + 1);
        String direction = recent ? " DESC" : " ASC";
        var rows = db.rows("""
SELECT CAST(r.service_record_id AS CHAR) service_record_id,%s sort_time
FROM service_record r JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
WHERE r.store_id=?
""".formatted(sort) + filter + " ORDER BY " + sort + direction + ",r.service_record_id" + direction + " LIMIT ?", args.toArray());
        String next = null;
        if (rows.size() > size) {
            rows = rows.subList(0, size);
            var last = rows.getLast();
            next = pages.cursor(last.get("sort_time") + "~" + last.get("service_record_id"), scope);
        }
        return map("items", rows.stream().map(row -> ServiceRecords.receipt(
                records.staff(store, row.get("service_record_id").toString()))).toList(), "next_cursor", next);
    }
}
