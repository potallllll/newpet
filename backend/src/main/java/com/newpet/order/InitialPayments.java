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
    private final SettlementActions settlements;

    InitialPayments(Data db, Writes writes, OrderViews views, SettlementActions settlements) {
        this.db = db;
        this.writes = writes;
        this.views = views;
        this.settlements = settlements;
    }

    private record Tender(String method, BigDecimal amount) {}

    private void completeBoardingOrderIfClosed(String store, String order) {
        db.write("""
UPDATE consumption_order o
SET order_status=IF(
  NOT EXISTS(SELECT 1 FROM boarding_stay b
    LEFT JOIN boarding_settlement_item i ON i.store_id=b.store_id AND i.order_id=b.order_id
      AND i.boarding_id=b.boarding_id
    WHERE b.store_id=o.store_id AND b.order_id=o.order_id
      AND (b.boarding_status<>'checked_out' OR i.boarding_id IS NULL))
  AND NOT EXISTS(SELECT 1 FROM order_settlement s WHERE s.store_id=o.store_id AND s.order_id=o.order_id
      AND s.settlement_scope='boarding_batch' AND s.settlement_status NOT IN ('paid','waived')),
  'completed','open'), order_amount_version=order_amount_version+1
WHERE o.store_id=? AND o.order_id=?
""", store, order);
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
        var root = settlements.lockOrder(store, order);
        settlements.lockSettlement(store, order, settlement);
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
                    var expected = positiveMoney(input, "final_receivable_amount");
                    if (!version.equals(root.get("version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    if (!expected.toPlainString().equals(before.get("final_receivable_amount")))
                        throw new Fault(409, "RECEIVABLE_AMOUNT_CONFLICT");
                    if (!"pending".equals(before.get("settlement_status"))
                            || !"open".equals(root.get("order_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    boolean boarding = "boarding".equals(root.get("order_type"))
                            && "boarding_batch".equals(before.get("settlement_scope"));
                    boolean service = SettlementActions.serviceOrder(root.get("order_type"))
                            && "whole_order".equals(before.get("settlement_scope"));
                    // Product inventory, wallet and coupon posting remain gated in later batches.
                    if (!boarding && !service) throw new Fault(503, "DEPENDENCY_UNAVAILABLE");
                    settlements.requireDue(store, order, root, before);

                    if (service && !db.rows(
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
                        var amount = positiveMoney(row, "payment_amount");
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
                                                    + " WHERE store_id=? AND settlement_id=? FOR UPDATE",
                                            store,
                                            settlement)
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
                    // The original order lock serializes all boarding batches. Paying one batch
                    // must not close the order or mutate pets/batches that were not paid here.
                    if (boarding) completeBoardingOrderIfClosed(store, order);
                    else db.write(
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
