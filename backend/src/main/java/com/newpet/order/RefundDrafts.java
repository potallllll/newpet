package com.newpet.order;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.stereotype.Component;

/** Staging only: no money, stock, coupon, settlement, order-version or outbox mutation. */
@Component
public class RefundDrafts {
    private final Data db;
    private final Writes writes;
    private final SettlementActions orders;
    private final RefundSummaries summaries;

    RefundDrafts(Data db, Writes writes, SettlementActions orders,RefundSummaries summaries) {
        this.db = db;
        this.writes = writes;
        this.orders = orders;
        this.summaries = summaries;
    }

    private static final String COLUMNS = """
            SELECT CAST(refund_request_id AS CHAR) id, CAST(refund_request_version AS CHAR) version,
                   request_state, request_payload FROM refund_request
            """;

    private Map<String,Object> view(String order, String settlement, Map<String,Object> row) {
        JsonNode payload = db.decode(row.get("request_payload"));
        return map("refund_request_id", row.get("id"), "refund_request_version", row.get("version"),
                "order_id", order, "settlement_id", settlement,
                "refund_requested_amount", payload.get("refund_requested_amount").textValue(),
                "refund_allocations", payload.get("refund_allocations"));
    }

    public Map<String,Object> current(String store, String order, String settlement) {
        // Check the path even when no draft exists. Another batch's draft is not this batch's data.
        db.one("SELECT settlement_id FROM order_settlement WHERE store_id=? AND order_id=? AND settlement_id=?",
                store, order, settlement);
        var rows = db.rows(COLUMNS + """
                WHERE store_id=? AND draft_guard=? AND settlement_id=?
                """, store, order, settlement);
        return rows.isEmpty() ? null : view(order, settlement, rows.getFirst());
    }

    private static Fault conflict() { return new Fault(409,"STATE_CONFLICT"); }
    private static Fault limit() { return new Fault(422,"REFUND_LIMIT_EXCEEDED"); }

    record Amounts(Map<String,BigDecimal> amounts, BigDecimal total, JsonNode tenders) {
        Map<String,Object> payload() {
            return map("refund_requested_amount",total.toPlainString(),"refund_allocations",tenders);
        }
    }

    Amounts parse(JsonNode input) {
        JsonNode tenders = input.path("refund_allocations");
        if (!tenders.isArray() || tenders.isEmpty() || tenders.size() > 5) throw Fault.bad();
        var amounts = new LinkedHashMap<String,BigDecimal>();
        BigDecimal total = BigDecimal.ZERO;
        for (JsonNode tender : tenders) {
            fields(tender, "refund_method", "refund_method_amount");
            String method = text(tender, "refund_method", 16);
            if (!Set.of("wallet","wechat","alipay","cash","other").contains(method)) throw Fault.bad();
            BigDecimal value = positiveMoney(tender, "refund_method_amount");
            if (amounts.putIfAbsent(method, value) != null) throw Fault.bad();
            total = total.add(value);
        }
        if (total.precision() > 19) throw limit(); // PositiveMoney and DECIMAL(19,2).
        return new Amounts(amounts, total, tenders);
    }

    /** The write path rechecks the same trusted original sources under the original order locks. */
    void checkCapacity(Actor actor,String order,String settlement,Amounts asked) {
        var projection=summaries.settlement(actor,order,settlement);
        if (!(projection.get("channels") instanceof List<?> channels)) throw Fault.unavailable();
        var capacity=new HashMap<String,BigDecimal>();
        for (Object entry:channels) {
            if (!(entry instanceof Map<?,?> channel)) throw Fault.unavailable();
            capacity.put((String)channel.get("payment_method"),
                    new BigDecimal((String)channel.get("remaining_refundable_amount")));
        }
        for (var entry:asked.amounts().entrySet())
            if (entry.getValue().compareTo(capacity.getOrDefault(entry.getKey(),BigDecimal.ZERO))>0) throw limit();
    }

    public void scope(Actor actor,String order,String settlement,String draft) {
        summaries.scopeSettlement(actor,order,settlement);
        if (draft!=null) db.one("""
                SELECT refund_request_id FROM refund_request
                WHERE store_id=? AND order_id=? AND settlement_id=? AND refund_request_id=?
                """,actor.store(),order,settlement,draft);
    }

    public void format(Action action,JsonNode input,String key) {
        Writes.validateKey(key);
        if (action==Action.CREATE) fields(input,"order_amount_version","refund_allocations");
        if (action==Action.EDIT) fields(input,"order_amount_version","refund_request_version","refund_allocations");
        if (action==Action.CLOSE) fields(input,"order_amount_version","refund_request_version");
        version(input,"order_amount_version");
        if (action!=Action.CREATE) version(input,"refund_request_version");
        if (action!=Action.CLOSE) parse(input);
    }

    public enum Action { CREATE, EDIT, CLOSE }

    public Map<String,Object> write(Action action, Actor actor, String order, String settlement,
                                    String id, JsonNode input, String key, String request) {
        String store = actor.store();
        var root = orders.lockOrder(store, order);
        var batch = db.one("""
                SELECT settlement_status FROM order_settlement
                WHERE store_id=? AND order_id=? AND settlement_id=? FOR UPDATE
                """, store, order, settlement);
        // Lock the stable draft (including closed rows for exact receipt replay), then the receipt.
        Map<String,Object> row;
        if (action == Action.CREATE) {
            var active = db.rows(COLUMNS + "WHERE store_id=? AND draft_guard=? FOR UPDATE", store,order);
            row = active.isEmpty() ? null : active.getFirst();
            fields(input,"order_amount_version","refund_allocations");
        } else {
            row = db.one(COLUMNS + """
                    WHERE store_id=? AND order_id=? AND settlement_id=? AND refund_request_id=? FOR UPDATE
                    """, store,order,settlement,id);
            if (action == Action.EDIT) fields(input,"order_amount_version","refund_request_version","refund_allocations");
            else fields(input,"order_amount_version","refund_request_version");
        }
        var ov = version(input,"order_amount_version");
        String rv = action == Action.CREATE ? null : version(input,"refund_request_version");
        var amounts = action == Action.CLOSE ? null : parse(input);
        Map<String,Object> before = action == Action.CREATE ? null : view(order,settlement,row);
        var actionKey = "refund.draft." + action.name().toLowerCase(Locale.ROOT);
        var result = writes.recorded(actor,store,actionKey,action == Action.CREATE ? settlement : id,
                key,input,request,null,"refund_request",before,
                after -> after.get("refund_request_id").toString(),
                action == Action.EDIT ? () -> before : null, () -> {
                    SettlementActions.checkVersion(root,ov);
                    if (action == Action.CREATE) {
                        if (row != null) throw conflict();
                    } else {
                        if (!rv.equals(row.get("version"))) throw new Fault(409,"VERSION_CONFLICT");
                        if (!"editing".equals(row.get("request_state"))) throw conflict();
                    }
                    if (action == Action.CLOSE) {
                        db.write("""
                                UPDATE refund_request SET request_state='closed', refund_request_version=refund_request_version+1,
                                  editing_staff_id=?, editing_platform_id=NULL
                                WHERE store_id=? AND order_id=? AND settlement_id=? AND refund_request_id=?
                                """,actor.staff(),store,order,settlement,id);
                        return map("refund_request_id",id,"request_state","closed","refund_request_version",
                                new java.math.BigInteger(rv).add(java.math.BigInteger.ONE).toString());
                    }
                    if (!"paid".equals(batch.get("settlement_status"))) throw limit();
                    checkCapacity(actor,order,settlement,amounts);
                    if (action == Action.EDIT && Objects.equals(before.get("refund_allocations"),amounts.tenders()))
                        return before;
                    String draftId;
                    if (action == Action.CREATE) {
                        db.write("""
                                INSERT INTO refund_request(store_id,order_id,settlement_id,editing_staff_id,
                                  request_state,request_payload,created_at)
                                VALUES(?,?,?,?,'editing',?,UTC_TIMESTAMP(3))
                                """,store,order,settlement,actor.staff(),db.encode(amounts.payload()));
                        draftId = db.lastId();
                    } else {
                        db.write("""
                                UPDATE refund_request SET request_payload=?,refund_request_version=refund_request_version+1,
                                  editing_staff_id=?,editing_platform_id=NULL
                                WHERE store_id=? AND order_id=? AND settlement_id=? AND refund_request_id=?
                                """,db.encode(amounts.payload()),actor.staff(),store,order,settlement,id);
                        draftId = id;
                    }
                    var saved = db.one(COLUMNS + "WHERE store_id=? AND order_id=? AND settlement_id=? AND refund_request_id=?",
                            store,order,settlement,draftId);
                    return view(order,settlement,saved);
                }, ignored -> {});
        return action == Action.CLOSE ? map("acknowledged",true) : result;
    }
}
