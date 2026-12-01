package com.newpet.order;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;

import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;

@Component
public class InitialPayments {
    private final Data db;
    private final Writes writes;
    private final OrderViews views;

    InitialPayments(Data db, Writes writes, OrderViews views) {
        this.db = db;
        this.writes = writes;
        this.views = views;
    }

    private record Tender(String method, BigDecimal amount) {}

    private BigDecimal positive(JsonNode input, String field) {
        String value = text(input, field, 20);
        if (!value.matches("(0|[1-9][0-9]{0,16})\\.[0-9]{2}")) throw Fault.bad();
        var amount = new BigDecimal(value);
        if (amount.signum() <= 0) throw Fault.bad();
        return amount;
    }

    public Map<String, Object> record(
            Actor actor,
            String order,
            String settlement,
            JsonNode input,
            String key,
            String request) {
        fields(
                input,
                "order_amount_version",
                "final_receivable_amount",
                "payment_splits",
                "payment_occurred_at",
                "coupon_lock_token");
        String store = actor.store();
        var root =
                db.one(
                        """
SELECT CAST(order_amount_version AS CHAR) version,customer_id,order_type,order_status
FROM consumption_order WHERE store_id=? AND order_id=? FOR UPDATE
""",
                        store,
                        order);
        db.one(
                "SELECT settlement_id FROM order_settlement WHERE store_id=? AND order_id=? AND"
                    + " settlement_id=? FOR UPDATE",
                store,
                order,
                settlement);
        var before = views.staffSettlement(store, order, settlement);
        return writes.recorded(
                actor,
                store,
                "payment.initial",
                settlement,
                key,
                input,
                request,
                null,
                "order_settlement",
                before,
                result -> settlement,
                () -> {
                    String version = id(text(input, "order_amount_version", 20));
                    var expected = positive(input, "final_receivable_amount");
                    if (!version.equals(root.get("version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    if (!expected.toPlainString().equals(before.get("final_receivable_amount")))
                        throw new Fault(409, "RECEIVABLE_AMOUNT_CONFLICT");
                    if (!"pending".equals(before.get("settlement_status"))
                            || !"open".equals(root.get("order_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    // Later batches must post inventory, wallet and coupon facts atomically.
                    if (!"wash_groom".equals(root.get("order_type"))
                            || !"whole_order".equals(before.get("settlement_scope")))
                        throw new Fault(503, "DEPENDENCY_UNAVAILABLE");
                    var services =
                            db.rows(
                                    "SELECT service_internal_status FROM service_record WHERE"
                                        + " store_id=? AND order_id=? ORDER BY service_record_id"
                                        + " FOR UPDATE",
                                    store,
                                    order);
                    if (services.isEmpty()
                            || services.stream()
                                    .anyMatch(
                                            s ->
                                                    !"completed"
                                                            .equals(
                                                                    s.get(
                                                                            "service_internal_status"))))
                        throw new Fault(409, "STATE_CONFLICT");

                    if (!db.rows(
                                    """
SELECT i.order_item_id FROM consumption_order_item i
LEFT JOIN service_record r ON r.store_id=i.store_id AND r.order_id=i.order_id AND r.store_pet_id=i.store_pet_id
WHERE i.store_id=? AND i.order_id=? AND (i.item_kind<>'service' OR r.service_record_id IS NULL)
LIMIT 1
""",
                                    store,
                                    order)
                            .isEmpty()) throw new Fault(409, "STATE_CONFLICT");

                    var rows = input.path("payment_splits");
                    if (!rows.isArray() || rows.isEmpty() || rows.size() > 2) throw Fault.bad();
                    var tenders = new ArrayList<Tender>();
                    var methods = new HashSet<String>();
                    BigDecimal total = BigDecimal.ZERO;
                    for (var row : rows) {
                        fields(row, "payment_method", "payment_amount", "external_collection_id");
                        String method = text(row, "payment_method", 16);
                        if (!Set.of("cash", "wechat", "alipay", "other", "wallet").contains(method)
                                || !methods.add(method)) throw Fault.bad();
                        var amount = positive(row, "payment_amount");
                        if (row.hasNonNull("external_collection_id")) {
                            id(text(row, "external_collection_id", 20));
                            throw new Fault(503, "DEPENDENCY_UNAVAILABLE");
                        }
                        tenders.add(new Tender(method, amount));
                        total = total.add(amount);
                    }
                    if (total.compareTo(expected) != 0)
                        throw new Fault(422, "PAYMENT_TOTAL_MISMATCH");
                    if (methods.contains("wallet")) throw new Fault(503, "DEPENDENCY_UNAVAILABLE");
                    if (input.hasNonNull("coupon_lock_token")
                            || !db.rows(
                                            "SELECT coupon_instance_id FROM coupon_settlement_lock"
                                                + " WHERE store_id=? AND order_id=? FOR UPDATE",
                                            store,
                                            order)
                                    .isEmpty()) throw new Fault(422, "COUPON_UNAVAILABLE");
                    Instant occurred = instant(text(input, "payment_occurred_at", 64)),
                            confirmed = db.now();
                    if (occurred.isAfter(confirmed) || utc(occurred).getYear() < 1000)
                        throw Fault.bad();
                    Object customer = root.get("customer_id");
                    db.write(
                            """
INSERT INTO payment_record(store_id,order_id,customer_id,settlement_id,record_kind,total_payment_amount,
  payment_occurred_at,payment_confirmed_at,payment_confirmed_by_staff_id)
VALUES(?,?,?,?,'initial_settlement',?,?,?,?)
""",
                            store,
                            order,
                            customer,
                            settlement,
                            total,
                            utc(occurred),
                            utc(confirmed),
                            actor.staff());
                    String payment = db.lastId();
                    int slot = 0;
                    for (Tender tender : tenders)
                        db.write(
                                """
INSERT INTO payment_split(store_id,settlement_id,payment_record_id,customer_id,split_slot,payment_method,payment_amount)
VALUES(?,?,?,?,?,?,?)
""",
                                store,
                                settlement,
                                payment,
                                customer,
                                ++slot,
                                tender.method(),
                                tender.amount());
                    db.write(
                            """
UPDATE order_settlement SET settlement_status='paid',settled_at=?,
  order_hold_released_at=IF(is_on_hold,?,order_hold_released_at),is_on_hold=FALSE
WHERE store_id=? AND order_id=? AND settlement_id=?
""",
                            utc(confirmed),
                            utc(confirmed),
                            store,
                            order,
                            settlement);
                    db.write(
                            "UPDATE consumption_order SET"
                                + " order_status='completed',order_amount_version=order_amount_version+1"
                                + " WHERE store_id=? AND order_id=?",
                            store,
                            order);
                    return map(
                            "payment_record_id",
                            payment,
                            "settlement",
                            views.staffSettlement(store, order, settlement));
                },
                result ->
                        db.write(
                                """
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,'payment.initial',?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""",
                                store,
                                "payment.initial:" + settlement,
                                order,
                                db.encode(
                                        map(
                                                "store_id",
                                                store,
                                                "order_id",
                                                order,
                                                "settlement_id",
                                                settlement,
                                                "payment_record_id",
                                                result.get("payment_record_id")))));
    }
}
