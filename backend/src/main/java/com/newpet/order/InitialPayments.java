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

    private final SettlementCoupons coupons;
    private final com.newpet.wallet.WalletPosting wallet;
    private final boolean localPosting;
    InitialPayments(Data db, Writes writes, OrderViews views, SettlementActions settlements,SettlementCoupons coupons,
                    com.newpet.wallet.WalletPosting wallet,org.springframework.core.env.Environment env) {
        this.coupons=coupons;this.wallet=wallet;
        localPosting=env.acceptsProfiles(org.springframework.core.env.Profiles.of("local & !prod & !production"))
                && "local".equals(env.getProperty("newpet.auth.environment"))
                && env.getProperty("newpet.coupon-foundation.enabled",Boolean.class,false)
                && env.getProperty("newpet.coupon-foundation.settlement-posting",Boolean.class,false);
        this.db = db;
        this.writes = writes;
        this.views = views;
        this.settlements = settlements;
    }

    private record Tender(String method, BigDecimal amount) {}
    public record PaymentInput(JsonNode body,String version,BigDecimal expected,List<Tender> tenders,
            BigDecimal total,boolean wallet,Instant occurred,String couponToken,boolean externalReference) {}

    /** Validate the wire shape before choosing any transactional write path, including replays. */
    public static PaymentInput parse(JsonNode input,String key) {
        fields(input,"order_amount_version","final_receivable_amount","payment_splits","payment_occurred_at","coupon_lock_token");
        Writes.validateKey(key);
        String version=version(input,"order_amount_version");
        BigDecimal expected=positiveMoney(input,"final_receivable_amount");
        var rows=input.path("payment_splits");
        if(!rows.isArray() || rows.isEmpty() || rows.size()>2) throw Fault.bad();
        List<Tender> tenders=new ArrayList<>();
        Set<String> methods=new HashSet<>();
        BigDecimal total=BigDecimal.ZERO;
        boolean externalReference=false;
        for(var row:rows) {
            fields(row,"payment_method","payment_amount","external_collection_id");
            String method=text(row,"payment_method",16);
            if(!Set.of("cash","wechat","alipay","other","wallet").contains(method) || !methods.add(method))
                throw Fault.bad();
            BigDecimal amount=positiveMoney(row,"payment_amount");
            if(row.hasNonNull("external_collection_id")) {
                id(text(row,"external_collection_id",20));
                externalReference=true;
            }
            tenders.add(new Tender(method,amount));total=total.add(amount);
        }
        boolean wallet=methods.contains("wallet");
        Instant occurred=null;
        if(input.has("payment_occurred_at") || !wallet || methods.size()>1) {
            String time=text(input,"payment_occurred_at",64);
            // Timestamp is RFC 3339: date, hour/minute/seconds, explicit offset and optional fraction.
            if(!time.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})"))
                throw Fault.bad();
            occurred=instant(time);
            if(utc(occurred).getYear()<1000 || utc(occurred).getYear()>9999) throw Fault.bad();
        }
        return new PaymentInput(input,version,expected,List.copyOf(tenders),total,wallet,occurred,couponToken(input,false),externalReference);
    }

    public boolean writeAllowed(PaymentInput input) {
        return !input.externalReference() && (!input.wallet() || localPosting);
    }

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

    private void completeOrder(String store, String order, Map<String,Object> root) {
        // Every batch transition already owns the order root. Paying/waiving A must
        // not close the order while B is still boarding or another batch is unsettled.
        if ("boarding".equals(root.get("order_type"))) completeBoardingOrderIfClosed(store, order);
        else db.write("""
UPDATE consumption_order SET order_status='completed',order_amount_version=order_amount_version+1
WHERE store_id=? AND order_id=?
""", store, order);
    }

    private void requireNoPayment(String store, String order, String settlement) {
        if (!db.rows("""
SELECT payment_record_id FROM payment_record WHERE store_id=? AND order_id=? AND settlement_id=?
LIMIT 1 FOR UPDATE
""",store,order,settlement).isEmpty()) throw new Fault(409, "STATE_CONFLICT");
    }

    private static String couponToken(JsonNode input,boolean waiver) {
        if(!input.hasNonNull("coupon_lock_token")) {
            if(waiver && input.has("coupon_lock_token")) throw Fault.bad();
            return null;
        }
        String token=text(input,"coupon_lock_token",512);
        if(token.codePoints().anyMatch(cp->Character.isWhitespace(cp)||Character.isSpaceChar(cp))) throw Fault.bad();
        return token;
    }
    private void checkCoupon(Actor actor,String order,String settlement,Map<String,Object> root,Map<String,Object> before,String token,boolean waiver) {
        String store=actor.store();boolean hasToken=token!=null;
        // Only an explicit local settlement switch may redeem a coupon. Everything below it
        // preserves the baseline behavior for existing callers without a managed quote.
        if(localPosting && hasToken) {
            coupons.redeem(actor,order,settlement,root,before,token);
            return;
        }
        var locks = db.rows("SELECT l.coupon_instance_id FROM coupon_settlement_lock l WHERE l.store_id=? AND l.settlement_id=?"
                + (waiver ? """
 AND (l.lock_expires_at>UTC_TIMESTAMP(3) OR EXISTS (SELECT 1 FROM audit_log a
 WHERE a.store_id=l.store_id AND a.object_type='order_settlement' AND a.object_id=CAST(l.settlement_id AS CHAR)
 AND a.action_key='settlement.coupon_lock' AND a.new_state->>'$.nonce'=HEX(l.lock_token)))
""" : "") + " FOR UPDATE OF l", store, settlement);
        // A managed quote that has just expired must first restore its undiscounted/manual price;
        // otherwise the old zero could be waived in the gap before the expiration worker runs.
        if (hasToken || !locks.isEmpty()) throw new Fault(422, "COUPON_UNAVAILABLE");
    }

    public Map<String,Object> waive(Actor actor, String order, String settlement,
                                    JsonNode input, String key, String request) {
        fields(input, "order_amount_version", "waiver_reason", "coupon_lock_token");
        Writes.validateKey(key);
        String token=couponToken(input,true);
        String store = actor.store(), expected = version(input, "order_amount_version");
        String why = text(input, "waiver_reason", 255).replaceAll("(?U)^[\\s\\uFEFF]+|[\\s\\uFEFF]+$", "");
        if (why.isEmpty()) throw Fault.bad();
        var normalized = (com.fasterxml.jackson.databind.node.ObjectNode) input.deepCopy();
        normalized.put("waiver_reason", why);
        var root = settlements.lockOrder(store, order);
        settlements.lockSettlement(store, order, settlement);
        var before = views.staffSettlement(store, order, settlement);
        // Replay is checked with the original object still authorized, ahead of any
        // current version/state/deadline check; replays never post a second sale.
        return writes.recorded(actor, store, "settlement.waived", settlement, key,
                new Writes.CanonicalRequest(normalized, input), request, why, "order_settlement", before,
                result -> settlement, () -> {
                    SettlementActions.checkVersion(root, expected);
                    SettlementActions.checkPending(root, before);
                    var stock = settlements.requireDue(store, order, root, before);
                    if (new BigDecimal(before.get("final_receivable_amount").toString()).signum() != 0)
                        throw new Fault(409, "STATE_CONFLICT");
                    requireNoPayment(store, order, settlement);
                    checkCoupon(actor,order,settlement,root,before,token,true);
                    settlements.sellIfProduct(stock, root, true);
                    var now = utc(db.now());
                    db.write("""
UPDATE order_settlement SET settlement_status='waived',waiver_reason=?,settled_at=?,
  order_hold_released_at=IF(is_on_hold,?,order_hold_released_at),is_on_hold=FALSE
WHERE store_id=? AND order_id=? AND settlement_id=?
""", why, now, now, store, order, settlement);
                    completeOrder(store, order, root);
                    return views.staffSettlement(store, order, settlement);
                }, result -> db.write("""
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,'settlement.waived',?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""", store, "settlement.waived:"+settlement, order,
                        db.encode(map("store_id",store,"order_id",order,"settlement_id",settlement))));
    }

    public Map<String, Object> record(
            Actor actor,
            String order,
            String settlement,
            PaymentInput input,
            String key,
            String request) {
        String store = actor.store();
        if(!writeAllowed(input)) {
            // Both the parent and the child must belong to the trusted active store. No locking reads
            // on business data, no idempotency placeholder, no finance writes: even replay is read-only.
            db.one("""
SELECT s.settlement_id FROM order_settlement s
JOIN consumption_order o ON o.store_id=s.store_id AND o.order_id=s.order_id
WHERE o.store_id=? AND o.order_id=? AND s.settlement_id=?
""",store,order,settlement);
            return writes.readOnlyStaffReplay(actor,store,"payment.initial",settlement,key,input.body())
                    .orElseThrow(Fault::unavailable);
        }
        var root = settlements.lockOrder(store, order);
        settlements.lockSettlement(store, order, settlement);
        var before = views.staffSettlement(store, order, settlement);
        return writes.recorded(
                actor,
                store,
                "payment.initial",
                settlement,
                key,
                input.body(),
                request,
                null,
                "order_settlement",
                before,
                result -> settlement,
                () -> {
                    var expected=input.expected();
                    if (!input.version().equals(root.get("version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    if (!expected.toPlainString().equals(before.get("final_receivable_amount")))
                        throw new Fault(409, "RECEIVABLE_AMOUNT_CONFLICT");
                    if (!"pending".equals(before.get("settlement_status"))
                            || !"open".equals(root.get("order_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    if (input.total().compareTo(expected) != 0)
                        throw new Fault(422, "PAYMENT_TOTAL_MISMATCH");
                    if(input.occurred()!=null && input.occurred().isAfter(db.now())) throw Fault.bad();
                    Object customer=root.get("customer_id");
                    var prep=input.wallet()?wallet.prepare(store,customer,
                            input.tenders().stream().filter(t->"wallet".equals(t.method())).findFirst().orElseThrow().amount()):null;
                    var stock=settlements.requireDue(store,order,root,before);
                    requireNoPayment(store, order, settlement);
                    var confirmed=db.now();
                    var occurred=input.occurred()==null?confirmed:input.occurred();
                    checkCoupon(actor,order,settlement,root,before,input.couponToken(),false);
                    settlements.sellIfProduct(stock, root, false);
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
                            input.total(),
                            utc(occurred),
                            utc(confirmed),
                            actor.staff());
                    String payment = db.lastId();
                    int slot = 0;
                    for (Tender tender : input.tenders()) {
                        int currentSlot=++slot;
                        if("wallet".equals(tender.method())) {
                            wallet.post(prep,store,customer,order,settlement,payment,currentSlot,confirmed);
                            continue;
                        }
                        db.write(
                                """
INSERT INTO payment_split(store_id,settlement_id,payment_record_id,customer_id,split_slot,payment_method,payment_amount)
VALUES(?,?,?,?,?,?,?)
""",
                                store,
                                settlement,
                                payment,
                                customer,
                                currentSlot,
                                tender.method(),
                                tender.amount());
                    }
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
                    completeOrder(store, order, root);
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
