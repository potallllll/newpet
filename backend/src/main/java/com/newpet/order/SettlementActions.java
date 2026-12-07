package com.newpet.order;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class SettlementActions {
    private final Data db;
    private final OrderViews views;
    private final Writes writes;

    SettlementActions(Data db, OrderViews views, Writes writes) {
        this.db = db;
        this.views = views;
        this.writes = writes;
    }

    public Map<String, Object> lockOrder(String store, String order) {
        return db.one(
                """
SELECT CAST(order_amount_version AS CHAR) version,customer_id,order_type,order_status
FROM consumption_order WHERE store_id=? AND order_id=? FOR UPDATE
""",
                store, order);
    }

    public void lockSettlement(String store, String order, String settlement) {
        db.one(
                "SELECT settlement_id FROM order_settlement WHERE store_id=? AND order_id=? AND settlement_id=? FOR UPDATE",
                store, order, settlement);
    }

    public String lockWholeSettlement(String store, String order) {
        return db.one(
                        """
SELECT CAST(settlement_id AS CHAR) id FROM order_settlement
WHERE store_id=? AND order_id=? AND settlement_scope='whole_order' FOR UPDATE
""",
                        store, order)
                .get("id").toString();
    }

    public static void checkVersion(Map<String, Object> order, String version) {
        if (!version.equals(order.get("version"))) throw new Fault(409, "VERSION_CONFLICT");
    }

    public static void checkPending(Map<String, Object> order, Map<String, Object> settlement) {
        if (!"open".equals(order.get("order_status")) || !"pending".equals(settlement.get("settlement_status")))
            throw new Fault(409, "STATE_CONFLICT");
    }

    public static boolean serviceOrder(Object type) {
        return Set.of("wash_groom", "independent_care").contains(type);
    }

    public List<Map<String, Object>> lockServices(String store, String order) {
        return db.rows(
                """
SELECT service_internal_status FROM service_record
WHERE store_id=? AND order_id=? ORDER BY service_record_id FOR UPDATE
""",
                store, order);
    }

    public void requireDue(String store, String order, Map<String, Object> root, Map<String, Object> settlement) {
        if (settlement.get("final_receivable_amount") == null)
            throw new Fault(409, "STATE_CONFLICT");
        if (serviceOrder(root.get("order_type")) && "whole_order".equals(settlement.get("settlement_scope"))) {
            var services = lockServices(store, order);
            if (services.stream().noneMatch(row -> Set.of("completed", "interrupted").contains(row.get("service_internal_status")))
                    || services.stream().anyMatch(row -> Set.of("not_started", "in_progress").contains(row.get("service_internal_status"))))
                throw new Fault(409, "STATE_CONFLICT");
        } else if ("boarding".equals(root.get("order_type"))
                && "boarding_batch".equals(settlement.get("settlement_scope"))) {
            var stays = db.rows(
                    """
SELECT b.boarding_status FROM boarding_settlement_item i JOIN boarding_stay b
 ON b.store_id=i.store_id AND b.order_id=i.order_id AND b.boarding_id=i.boarding_id
WHERE i.store_id=? AND i.order_id=? AND i.settlement_id=? ORDER BY b.boarding_id FOR UPDATE OF b
""",
                    store, order, settlement.get("settlement_id"));
            if (stays.isEmpty() || stays.stream().anyMatch(row -> !"checked_out".equals(row.get("boarding_status"))))
                throw new Fault(409, "STATE_CONFLICT");
        } else throw new Fault(409, "STATE_CONFLICT");
    }

    public void advance(String store, String order) {
        db.write(
                "UPDATE consumption_order SET order_amount_version=order_amount_version+1 WHERE store_id=? AND order_id=?",
                store, order);
    }

    public void checkNoCouponLock(String store, String settlement) {
        if (!db.rows("SELECT 1 FROM coupon_settlement_lock WHERE store_id=? AND settlement_id=? FOR UPDATE",
                store, settlement).isEmpty()) throw new Fault(409, "STATE_CONFLICT");
    }

    public void setFinal(String store, String order, String settlement, BigDecimal amount) {
        db.write(
                "UPDATE order_settlement SET final_receivable_amount=? WHERE store_id=? AND order_id=? AND settlement_id=?",
                amount, store, order, settlement);
    }

    public enum Action { ADJUST, HOLD, RELEASE, CONTACT }

    public Map<String, Object> mutate(Actor actor, String order, String settlement, JsonNode input,
                                      String key, String request, Action action) {
        switch (action) {
            case ADJUST -> fields(input, "order_amount_version", "final_receivable_amount", "manual_adjustment_reason");
            case HOLD, RELEASE -> fields(input, "order_amount_version", "audit_reason");
            case CONTACT -> fields(input, "order_amount_version", "order_collection_contacted_at", "order_collection_note");
        }
        String store = actor.store();
        var root = lockOrder(store, order);
        lockSettlement(store, order, settlement);
        var before = views.staffSettlement(store, order, settlement);
        String version = version(input, "order_amount_version");
        String reasonField = action == Action.ADJUST ? "manual_adjustment_reason" : "audit_reason";
        String reason = reason(input, reasonField);
        BigDecimal amount = action == Action.ADJUST ? money(input, "final_receivable_amount") : null;
        Instant contacted = input.has("order_collection_contacted_at")
                ? instant(text(input, "order_collection_contacted_at", 64)) : null;
        String note = input.has("order_collection_note") ? contactNote(input.get("order_collection_note")) : null;
        var normalized = (com.fasterxml.jackson.databind.node.ObjectNode) input.deepCopy();
        normalized.put(reasonField, reason);
        if (contacted != null) normalized.put("order_collection_contacted_at", contacted.toString());
        if (input.has("order_collection_note")) normalized.put("order_collection_note", note);
        var actionKey = switch (action) {
            case ADJUST -> "settlement.adjust";
            case HOLD -> "settlement.hold";
            case RELEASE -> "settlement.release_hold";
            case CONTACT -> "settlement.hold_contact";
        };
        var auditBefore = new LinkedHashMap<>(before);
        if (action == Action.CONTACT) {
            var contacts = db.rows(
                    """
SELECT new_state FROM audit_log
WHERE store_id=? AND object_type='order_settlement' AND object_id=? AND action_key=?
ORDER BY audit_log_id DESC LIMIT 1
""",
                    store, settlement, actionKey);
            if (!contacts.isEmpty()) {
                var prior = db.decode(contacts.getFirst().get("new_state"));
                for (String field : List.of("order_collection_contacted_at", "order_collection_note"))
                    auditBefore.put(field, prior.path(field).isNull() ? null : prior.path(field).asText(null));
            }
        }
        var receipt = writes.recorded(
                actor, store, actionKey, settlement, key, new Writes.CanonicalRequest(normalized, input),
                request, reason, "order_settlement", auditBefore, row -> settlement,
                action == Action.CONTACT && contacted == null && note == null ? () -> before : null, () -> {
                    checkVersion(root, version);
                    checkPending(root, before);
                    boolean held = Boolean.TRUE.equals(before.get("order_on_hold"));
                    switch (action) {
                        case ADJUST -> {
                            if (before.get("original_receivable_amount") == null)
                                throw new Fault(409, "STATE_CONFLICT");
                            checkNoCouponLock(store, settlement);
                            if ("boarding".equals(root.get("order_type"))) requireDue(store, order, root, before);
                            setFinal(store, order, settlement, amount);
                        }
                        case HOLD -> {
                            if (held) throw new Fault(409, "STATE_CONFLICT");
                            requireDue(store, order, root, before);
                            if ("boarding".equals(root.get("order_type"))) checkNoCouponLock(store, settlement);
                            db.write(
                                    """
UPDATE order_settlement SET is_on_hold=TRUE,order_held_at=UTC_TIMESTAMP(3),order_hold_released_at=NULL
WHERE store_id=? AND order_id=? AND settlement_id=?
""",
                                    store, order, settlement);
                        }
                        case RELEASE -> {
                            if (!held) throw new Fault(409, "STATE_CONFLICT");
                            db.write(
                                    """
UPDATE order_settlement SET is_on_hold=FALSE,order_hold_released_at=UTC_TIMESTAMP(3)
WHERE store_id=? AND order_id=? AND settlement_id=?
""",
                                    store, order, settlement);
                        }
                        case CONTACT -> {
                            if (!held) throw new Fault(409, "STATE_CONFLICT");
                            if (contacted != null && (contacted.isAfter(db.now()) || utc(contacted).getYear() < 1000))
                                throw Fault.bad();
                            if (contacted == null && note == null) return auditBefore;
                        }
                    }
                    advance(store, order);
                    var after = views.staffSettlement(store, order, settlement);
                    if (action == Action.CONTACT) {
                        after.put("order_collection_contacted_at", contacted);
                        after.put("order_collection_note", note);
                    }
                    return after;
                }, ignored -> {});
        receipt.remove("order_collection_contacted_at");
        receipt.remove("order_collection_note");
        return receipt;
    }

    private static String contactNote(JsonNode value) {
        if (!value.isTextual() || value.asText().isEmpty()
                || value.asText().codePointCount(0, value.asText().length()) > 500) throw Fault.bad();
        return value.asText().isBlank() ? null : value.asText().strip();
    }
}
