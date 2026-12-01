package com.newpet.service;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import org.springframework.stereotype.Component;
import java.util.*;

@Component
public class AppointmentConversion {
    private final Data db;
    private final Writes writes;

    AppointmentConversion(Data db, Writes writes) {
        this.db = db;
        this.writes = writes;
    }

    public Map<String, Object> convert(
            Actor actor, String appt, JsonNode input, String key, String request) {
        fields(input, "appointment_version", "boarded_pets");
        String store = actor.store(), version = id(text(input, "appointment_version", 20));
        var a =
                db.one(
                        """
SELECT appointment_status,appointment_type,CAST(appointment_version AS CHAR) appointment_version,customer_id
FROM appointment WHERE store_id=? AND appointment_id=? FOR UPDATE
""",
                        store,
                        appt);
        return writes.recorded(
                actor,
                store,
                "appointment.convert",
                appt,
                key,
                input,
                request,
                null,
                "appointment",
                a,
                result -> appt,
                () -> {
                    if (!version.equals(a.get("appointment_version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    if (!"confirmed".equals(a.get("appointment_status"))
                            || !db.rows(
                                            "SELECT 1 FROM consumption_order WHERE store_id=? AND"
                                                + " appointment_id=?",
                                            store,
                                            appt)
                                    .isEmpty()) throw new Fault(409, "STATE_CONFLICT");
                    if (!"wash_groom".equals(a.get("appointment_type")))
                        throw new Fault(422, "CHECK_REQUIRED");
                    if (input.hasNonNull("boarded_pets")) throw Fault.bad();
                    var customer = a.get("customer_id");
                    var lines =
                            db.rows(
                                    """
SELECT i.store_pet_id,i.service_item_id,i.service_item_snapshot,
       i.service_item_snapshot->>'$.service_item_name' name,
       i.service_item_snapshot->>'$.business_item_category' category,
       i.service_item_snapshot->>'$.reference_price' price
FROM appointment_revision_item i
WHERE i.store_id=? AND i.customer_id=? AND i.appointment_revision_id=(
    SELECT MAX(appointment_revision_id) FROM appointment_revision
    WHERE store_id=? AND customer_id=? AND appointment_id=? AND revision_status='accepted')
ORDER BY i.line_no
""",
                                    store,
                                    customer,
                                    store,
                                    customer,
                                    appt);
                    if (lines.isEmpty()) throw new Fault(409, "STATE_CONFLICT");
                    db.write(
                            """
INSERT INTO consumption_order(store_id,customer_id,appointment_id,order_type,order_status,
    source_channel,order_performance_staff_id,occurred_at,created_at)
VALUES(?,?,?,'wash_groom','open','mini_program',?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""",
                            store,
                            customer,
                            appt,
                            actor.staff());
                    String order = db.lastId();
                    var services = new ArrayList<String>();
                    for (var line : lines) {
                        if (!Set.of("wash", "groom").contains(String.valueOf(line.get("category"))))
                            throw new Fault(409, "STATE_CONFLICT");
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
                        var item = db.lastId();
                        db.write(
                                """
INSERT INTO service_record(store_id,order_id,order_item_id,store_pet_id,service_type,service_internal_status)
VALUES(?,?,?,?,?,'not_started')
""",
                                store,
                                order,
                                item,
                                line.get("store_pet_id"),
                                line.get("category"));
                        services.add(db.lastId());
                    }
                    db.write(
                            """
INSERT INTO order_settlement(store_id,order_id,settlement_scope,settlement_status,
    original_receivable_amount,final_receivable_amount,created_at)
SELECT ?,?,'whole_order','pending',SUM(item_original_amount),SUM(item_original_amount),UTC_TIMESTAMP(3)
FROM consumption_order_item WHERE store_id=? AND order_id=?
""",
                            store,
                            order,
                            store,
                            order);
                    db.write(
                            "UPDATE appointment SET appointment_version=appointment_version+1 WHERE"
                                + " store_id=? AND appointment_id=?",
                            store,
                            appt);
                    return newOrder(store, order, services);
                },
                result ->
                        writes.event(
                                store,
                                "appointment.convert",
                                appt,
                                db.one(
                                                "SELECT appointment_version v FROM appointment"
                                                    + " WHERE store_id=? AND appointment_id=?",
                                                store,
                                                appt)
                                        .get("v")
                                        .toString()));
    }

    // Conversion receipt reflects only the pending, unpaid order created in this transaction.
    private Map<String, Object> newOrder(String store, String order, List<String> services) {
        var header =
                db.one(
                        """
SELECT CAST(o.order_id AS CHAR) order_id,CAST(o.store_id AS CHAR) store_id,o.order_type,
  'pending' customer_visible_status,'unpaid' payment_status,CAST(s.original_receivable_amount AS CHAR) original_receivable_amount,
  CAST(s.final_receivable_amount AS CHAR) final_receivable_amount,'0.00' paid_amount,'0.00' refund_amount,o.created_at,
  CAST(o.customer_id AS CHAR) customer_id,CAST(o.order_performance_staff_id AS CHAR) order_performance_staff_id,
  CAST(o.order_amount_version AS CHAR) order_amount_version,CAST(s.settlement_id AS CHAR) settlement_id
FROM consumption_order o JOIN order_settlement s ON s.store_id=o.store_id AND s.order_id=o.order_id
WHERE o.store_id=? AND o.order_id=?
""",
                        store,
                        order);
        var customer = header.remove("customer_id");
        var staff = header.remove("order_performance_staff_id");
        var version = header.remove("order_amount_version");
        var settlement =
                map(
                        "settlement_id",
                        header.remove("settlement_id"),
                        "order_id",
                        order,
                        "order_amount_version",
                        version,
                        "settlement_scope",
                        "whole_order",
                        "settlement_status",
                        "pending",
                        "manual_adjustment_amount",
                        "0.00",
                        "settled_at",
                        null,
                        "order_on_hold",
                        false,
                        "order_held_at",
                        null,
                        "order_hold_released_at",
                        null,
                        "boarding_ids",
                        List.of(),
                        "coupon_instance_id",
                        null);
        for (String field :
                List.of(
                        "payment_status",
                        "paid_amount",
                        "refund_amount",
                        "original_receivable_amount",
                        "final_receivable_amount")) settlement.put(field, header.get(field));
        var items =
                db.rows(
                        """
SELECT CAST(order_item_id AS CHAR) order_item_id,CAST(store_pet_id AS CHAR) pet_id,
  CAST(service_item_id AS CHAR) service_item_id,NULL sku_id,item_snapshot->>'$.service_item_name' item_name,
  requested_quantity,confirmed_quantity,CAST(item_original_unit_price AS CHAR) item_original_unit_price,
  CAST(item_original_amount AS CHAR) item_original_amount FROM consumption_order_item
WHERE store_id=? AND order_id=? ORDER BY order_item_id
""",
                        store,
                        order);
        return map(
                "order",
                header,
                "customer_id",
                customer,
                "order_performance_staff_id",
                staff,
                "order_amount_version",
                version,
                "items",
                items,
                "settlements",
                List.of(settlement),
                "service_record_ids",
                services,
                "boarding_ids",
                List.of(),
                "order_hold_expires_at",
                null);
    }
}
