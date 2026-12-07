package com.newpet.service;

import static com.newpet.core.Data.*;

import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.order.OrderViews;

import org.springframework.stereotype.Component;

import java.util.*;

@Component
public class AppointmentOrderLines {
    private final Data db;
    private final OrderViews views;

    AppointmentOrderLines(Data db, OrderViews views) {
        this.db = db;
        this.views = views;
    }

    public void createLine(String store, Object customer, String order, Map<String, Object> line) {
        if (!Set.of("wash", "groom").contains(String.valueOf(line.get("category"))))
            throw new Fault(409, "STATE_CONFLICT");
        String item = insertLine(store, customer, order, line);
        db.write(
                """
INSERT INTO service_record(store_id,order_id,order_item_id,store_pet_id,service_type,service_internal_status)
VALUES(?,?,?,?,?,'not_started')
""",
                store, order, item, line.get("store_pet_id"), line.get("category"));
    }

    String insertLine(String store, Object customer, String order, Map<String, Object> line) {
        db.write(
                """
INSERT INTO consumption_order_item(store_id,customer_id,order_id,store_pet_id,service_item_id,
  item_kind,requested_quantity,confirmed_quantity,item_original_unit_price,item_original_amount,item_snapshot)
VALUES(?,?,?,?,?,'service',1,1,?,?,?)
""",
                store,
                customer,
                order,
                line.get("store_pet_id"),
                line.get("service_item_id"),
                line.get("price"),
                line.get("price"),
                line.get("service_item_snapshot"));
        return db.lastId();
    }

    public void revise(
            Actor actor,
            String store,
            Object customer,
            String order,
            String proposal,
            String request) {
        var existing =
                db.rows(
                        """
SELECT CAST(i.order_item_id AS CHAR) item_id,CAST(i.store_pet_id AS CHAR) store_pet_id,
  CAST(i.service_item_id AS CHAR) service_item_id,i.item_kind,i.item_snapshot,
  CAST(r.service_record_id AS CHAR) service_id,r.service_internal_status,r.service_started_at
FROM consumption_order_item i LEFT JOIN service_record r ON r.store_id=i.store_id
  AND r.order_id=i.order_id AND r.order_item_id=i.order_item_id
WHERE i.store_id=? AND i.order_id=? ORDER BY i.order_item_id FOR UPDATE
""",
                        store,
                        order);
        if (existing.isEmpty()
                || existing.stream()
                        .anyMatch(
                                row ->
                                        !"service".equals(row.get("item_kind"))
                                                || !"not_started"
                                                        .equals(row.get("service_internal_status"))
                                                || row.get("service_started_at") != null))
            throw new Fault(409, "STATE_CONFLICT");
        var settlement =
                db.one(
                        """
SELECT settlement_id,settlement_status,manual_adjustment_amount,is_on_hold FROM order_settlement
WHERE store_id=? AND order_id=? AND settlement_scope='whole_order' FOR UPDATE
""",
                        store,
                        order);
        if (!"pending".equals(settlement.get("settlement_status"))
                || !(settlement.get("manual_adjustment_amount")
                        instanceof java.math.BigDecimal amount)
                || amount.signum() != 0
                || Boolean.TRUE.equals(settlement.get("is_on_hold"))
                || !db.rows(
                                "SELECT 1 FROM coupon_settlement_lock WHERE store_id=? AND"
                                    + " order_id=? FOR UPDATE",
                                store,
                                order)
                        .isEmpty()
                || !db.rows(
                                "SELECT 1 FROM payment_record WHERE store_id=? AND order_id=? FOR"
                                    + " UPDATE",
                                store,
                                order)
                        .isEmpty()) throw new Fault(409, "STATE_CONFLICT");
        var prepared =
                db.rows(
                        """
SELECT CAST(store_pet_id AS CHAR) store_pet_id,CAST(service_item_id AS CHAR) service_item_id,service_item_snapshot,
  service_item_snapshot->>'$.business_item_category' category,service_item_snapshot->>'$.reference_price' price
FROM appointment_revision_item WHERE store_id=? AND customer_id=? AND appointment_revision_id=? ORDER BY line_no
""",
                        store,
                        customer,
                        proposal);
        var byPet = new LinkedHashMap<Object, Map<String, Object>>();
        prepared.forEach(line -> byPet.put(line.get("store_pet_id"), line));
        boolean changed =
                existing.size() != prepared.size()
                        || existing.stream()
                                .anyMatch(
                                        old -> {
                                            var next = byPet.get(old.get("store_pet_id"));
                                            return next == null
                                                    || !Objects.equals(
                                                            old.get("service_item_id"),
                                                            next.get("service_item_id"))
                                                    || !Objects.equals(
                                                            old.get("item_snapshot"),
                                                            next.get("service_item_snapshot"));
                                        });
        if (!changed) return;
        var before = views.detail(store, order, null);
        for (var old : existing) {
            var next = byPet.remove(old.get("store_pet_id"));
            if (next == null) {
                Object service = old.get("service_id");
                if (!db.rows(
                                        "SELECT 1 FROM service_media WHERE store_id=? AND"
                                            + " service_record_id=? FOR SHARE",
                                        store,
                                        service)
                                .isEmpty()
                        || !db.rows(
                                        "SELECT 1 FROM pet_weight_record WHERE store_id=? AND"
                                            + " service_record_id=? FOR SHARE",
                                        store,
                                        service)
                                .isEmpty()) throw new Fault(409, "STATE_CONFLICT");
                db.write(
                        "DELETE FROM service_record WHERE store_id=? AND service_record_id=?",
                        store,
                        old.get("service_id"));
                db.write(
                        "DELETE FROM consumption_order_item WHERE store_id=? AND order_item_id=?",
                        store,
                        old.get("item_id"));
            } else if (!Objects.equals(old.get("item_snapshot"), next.get("service_item_snapshot"))
                    || !Objects.equals(old.get("service_item_id"), next.get("service_item_id"))) {
                db.write(
                        """
UPDATE consumption_order_item SET service_item_id=?,item_original_unit_price=?,item_original_amount=?,item_snapshot=?
WHERE store_id=? AND order_item_id=?
""",
                        next.get("service_item_id"),
                        next.get("price"),
                        next.get("price"),
                        next.get("service_item_snapshot"),
                        store,
                        old.get("item_id"));
                db.write(
                        "UPDATE service_record SET"
                            + " service_type=?,service_record_version=service_record_version+1"
                            + " WHERE store_id=? AND service_record_id=?",
                        next.get("category"),
                        store,
                        old.get("service_id"));
            }
        }
        for (var row : byPet.values()) createLine(store, customer, order, row);
        var sum =
                db.one(
                                "SELECT SUM(item_original_amount) amount FROM"
                                    + " consumption_order_item WHERE store_id=? AND order_id=?",
                                store,
                                order)
                        .get("amount");
        db.write(
                "UPDATE order_settlement SET original_receivable_amount=?,final_receivable_amount=?"
                    + " WHERE store_id=? AND settlement_id=?",
                sum,
                sum,
                store,
                settlement.get("settlement_id"));
        db.write(
                "UPDATE consumption_order SET order_amount_version=order_amount_version+1 WHERE"
                    + " store_id=? AND order_id=?",
                store,
                order);
        var after = views.detail(store, order, null);
        boolean employee = "staff".equals(actor.audience());
        String actorType =
                employee ? ("merchant_owner".equals(actor.role()) ? "owner" : "staff") : "customer";
        db.write(
                """
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,related_request_id,audit_created_at)
VALUES(?,?,?,'appointment.revise_unstarted_order','consumption_order',?,?,?,?,UTC_TIMESTAMP(3))
""",
                store,
                actorType,
                employee ? actor.staff() : actor.user(),
                order,
                db.encode(before),
                db.encode(after),
                request);
    }
}
