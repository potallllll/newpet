package com.newpet.boarding;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.catalog.BusinessHours;
import com.newpet.core.*;
import com.newpet.order.*;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class BoardingCheckout {
    private final Data db;
    private final Writes writes;
    private final OrderViews orders;
    private final SettlementActions settlements;
    private final BoardingViews views;

    BoardingCheckout(Data db, Writes writes, OrderViews orders, SettlementActions settlements, BoardingViews views) {
        this.db = db;
        this.writes = writes;
        this.orders = orders;
        this.settlements = settlements;
        this.views = views;
    }

    public Map<String, Object> rate(Actor actor, String boarding, JsonNode input, String key, String request) {
        fields(input, "order_amount_version", "row_version", "item_original_unit_price", "audit_reason");
        String store = actor.store();
        String order = db.one("""
SELECT CAST(order_id AS CHAR) id FROM boarding_stay WHERE store_id=? AND boarding_id=?
""", store, boarding).get("id").toString();
        var root = settlements.lockOrder(store, order);
        db.one("""
SELECT boarding_id FROM boarding_stay WHERE store_id=? AND order_id=? AND boarding_id=? FOR UPDATE
""", store, order, boarding);
        var before = views.detail(store, boarding, null);
        String reason = reason(input, "audit_reason");
        ObjectNode normalized = input.deepCopy();
        normalized.put("audit_reason", reason);
        var rate = positiveMoney(input, "item_original_unit_price");
        return writes.recorded(actor, store, "boarding.rate", boarding, key,
                new Writes.CanonicalRequest(normalized, input), request, reason,
                "boarding_stay", before, row -> boarding, () -> before, () -> {
                    SettlementActions.checkVersion(root, version(input, "order_amount_version"));
                    if (!version(input, "row_version").equals(before.get("row_version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    if (!"open".equals(root.get("order_status")) || !"in_store".equals(before.get("boarding_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    if (rate.toPlainString().equals(before.get("item_original_unit_price"))) return before;
                    db.write("""
UPDATE consumption_order_item SET item_original_unit_price=? WHERE store_id=? AND order_id=? AND order_item_id=?
""", rate, store, order, before.get("order_item_id"));
                    db.write("""
UPDATE boarding_stay SET row_version=row_version+1 WHERE store_id=? AND boarding_id=?
""", store, boarding);
                    settlements.advance(store, order);
                    return views.detail(store, boarding, null);
                }, ignored -> {});
    }

    private record Times(String version, Instant in, Instant out) {}
    private record Line(String stay, String item, BigDecimal rate, Times times) {
        long nights() {
            return billableNights(times.in(), times.out());
        }

        BigDecimal base() {
            return rate.multiply(BigDecimal.valueOf(nights()));
        }
    }

    static long billableNights(Instant in, Instant out) {
        return ChronoUnit.DAYS.between(in.atZone(BusinessHours.ZONE).toLocalDateTime().minusHours(3).toLocalDate(),
                out.atZone(BusinessHours.ZONE).toLocalDateTime().minusHours(3).toLocalDate());
    }

    public Map<String, Object> confirm(Actor actor, String order, String settlement, JsonNode input,
                                       String key, String request) {
        boolean correct = settlement != null;
        if (correct) fields(input, "order_amount_version", "items", "audit_reason");
        else fields(input, "order_amount_version", "items");
        String store = actor.store();
        var root = settlements.lockOrder(store, order);
        if (!"boarding".equals(root.get("order_type"))) throw new Fault(409, "STATE_CONFLICT");
        if (correct) settlements.lockSettlement(store, order, settlement);
        var before = correct ? new LinkedHashMap<>(orders.staffSettlement(store, order, settlement))
                : new LinkedHashMap<String, Object>();
        if (correct && !"boarding_batch".equals(before.get("settlement_scope"))) throw Fault.missing();
        var desired = parseTimes(input.path("items"));
        before.put("boarding_times", timesSnapshot(store, order, desired.keySet()));
        String reason = reason(input, "audit_reason");
        ObjectNode normalized = input.deepCopy();
        if (correct) normalized.put("audit_reason", reason);
        var result = writes.recorded(actor, store, correct ? "boarding.correct_times" : "boarding.check_out",
                correct ? settlement : order, key, new Writes.CanonicalRequest(normalized, input), request,
                reason, "order_settlement", before,
                row -> row.get("settlement_id").toString(), correct ? () -> before : null, () -> {
                    SettlementActions.checkVersion(root, version(input, "order_amount_version"));
                    if (!"open".equals(root.get("order_status"))) throw new Fault(409, "STATE_CONFLICT");
                    if (correct) {
                        SettlementActions.checkPending(root, before);
                        settlements.checkNoCouponLock(store, settlement);
                    }
                    var lines = new ArrayList<Line>();
                    Instant now = db.now();
                    boolean changed = false;
                    for (var entry : desired.entrySet()) {
                        String stay = entry.getKey();
                        Times times = entry.getValue();
                        var row = db.one("""
SELECT CAST(b.order_item_id AS CHAR) item,CAST(b.row_version AS CHAR) version,
  b.boarding_status,b.check_in_at,b.expected_checkout_at,b.actual_checkout_at,i.item_original_unit_price,
  CAST(x.settlement_id AS CHAR) settlement_id
FROM boarding_stay b JOIN consumption_order_item i
  ON i.store_id=b.store_id AND i.order_id=b.order_id AND i.order_item_id=b.order_item_id
LEFT JOIN boarding_settlement_item x ON x.store_id=b.store_id AND x.boarding_id=b.boarding_id
WHERE b.store_id=? AND b.order_id=? AND b.boarding_id=? FOR UPDATE OF b,i
""", store, order, stay);
                        if (correct && !settlement.equals(row.get("settlement_id"))) throw Fault.missing();
                        if (!times.version().equals(row.get("version"))) throw new Fault(409, "VERSION_CONFLICT");
                        if (!(correct ? "checked_out" : "in_store").equals(row.get("boarding_status")))
                            throw new Fault(409, "STATE_CONFLICT");
                        if (times.out().isBefore(times.in()) || times.out().isAfter(now)
                                || !times.in().isBefore(instant(row.get("expected_checkout_at").toString()))
                                || utc(times.in()).getYear() < 1000) throw Fault.bad();
                        if (!times.in().equals(instant(row.get("check_in_at").toString()))
                                || row.get("actual_checkout_at") == null
                                || !times.out().equals(instant(row.get("actual_checkout_at").toString()))) {
                            changed = true;
                            lines.add(new Line(stay, row.get("item").toString(),
                                    (BigDecimal)row.get("item_original_unit_price"), times));
                        }
                    }
                    if (correct && !changed) return before;
                    String batch = settlement;
                    if (!correct) {
                        db.write("""
INSERT INTO order_settlement(store_id,order_id,settlement_scope,settlement_status,
  original_receivable_amount,final_receivable_amount,created_at)
VALUES(?,?,'boarding_batch','pending',0.00,0.00,UTC_TIMESTAMP(3))
""", store, order);
                        batch = db.lastId();
                    }
                    for (Line line : lines) confirmLine(store, order, batch, line, correct);
                    var total = (BigDecimal)db.one("""
SELECT SUM(base_amount) total FROM boarding_settlement_item WHERE store_id=? AND order_id=? AND settlement_id=?
""", store, order, batch).get("total");
                    var original = correct ? new BigDecimal(before.get("manual_adjustment_amount").toString()) : BigDecimal.ZERO;
                    var receivable = total.add(original);
                    if (total.precision() > 19 || receivable.precision() > 19 || receivable.signum() < 0) throw Fault.bad();
                    db.write("""
UPDATE order_settlement SET original_receivable_amount=?,final_receivable_amount=?
WHERE store_id=? AND order_id=? AND settlement_id=?
""", total, receivable, store, order, batch);
                    settlements.advance(store, order);
                    var after = orders.staffSettlement(store, order, batch);
                    after.put("boarding_times", timesSnapshot(store, order, desired.keySet()));
                    if (!correct)
                        for (var line : lines) writes.event(store, "boarding.check_out", line.stay(), "1",
                                map("boarding_id", line.stay(), "order_id", order, "customer_id", root.get("customer_id")));
                    return after;
                }, ignored -> {});
        result.remove("boarding_times");
        return result;
    }

    private void confirmLine(String store, String order, String batch, Line line, boolean correct) {
        if (line.base().precision() > 19) throw Fault.bad();
        db.write("""
UPDATE boarding_stay SET boarding_status='checked_out',check_in_at=?,actual_checkout_at=?,
  boarding_checkout_confirmed_at=COALESCE(boarding_checkout_confirmed_at,UTC_TIMESTAMP(3)),
  boarding_billable_nights=?,row_version=row_version+1
WHERE store_id=? AND order_id=? AND boarding_id=?
""", utc(line.times().in()), utc(line.times().out()), line.nights(), store, order, line.stay());
        db.write("""
UPDATE consumption_order_item SET item_original_amount=? WHERE store_id=? AND order_id=? AND order_item_id=?
""", line.base(), store, order, line.item());
        if (correct)
            db.write("""
UPDATE boarding_settlement_item SET nights_snapshot=? WHERE store_id=? AND order_id=? AND settlement_id=? AND boarding_id=?
""", line.nights(), store, order, batch, line.stay());
        else
            db.write("""
INSERT INTO boarding_settlement_item(store_id,order_id,settlement_id,boarding_id,order_item_id,rate_snapshot,nights_snapshot)
VALUES(?,?,?,?,?,?,?)
""", store, order, batch, line.stay(), line.item(), line.rate(), line.nights());
    }

    private List<Map<String, Object>> timesSnapshot(String store, String order, Set<String> ids) {
        return ids.stream().map(stay -> db.one("""
SELECT CAST(boarding_id AS CHAR) boarding_id,check_in_at,actual_checkout_at,
  boarding_checkout_confirmed_at,boarding_billable_nights,CAST(row_version AS CHAR) row_version
FROM boarding_stay WHERE store_id=? AND order_id=? AND boarding_id=?
""", store, order, stay)).toList();
    }

    private static Map<String, Times> parseTimes(JsonNode items) {
        if (!items.isArray() || items.isEmpty() || items.size() > 20) throw Fault.bad();
        var times = new TreeMap<String, Times>();
        for (JsonNode row : items) {
            fields(row, "boarding_id", "row_version", "check_in_at", "actual_checkout_at");
            var value = new Times(version(row, "row_version"), instant(text(row, "check_in_at", 64)),
                    instant(text(row, "actual_checkout_at", 64)));
            if (times.putIfAbsent(version(row, "boarding_id"), value) != null) throw Fault.bad();
        }
        return times;
    }
}
