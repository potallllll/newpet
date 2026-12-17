package com.newpet.order;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.Map;
import java.util.Objects;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** C2 local, cash-only append. No wallet debit, repricing, coupon activity or inventory movement. */
@Component
@Transactional(propagation=Propagation.MANDATORY)
public class SupplementalPayments {
    private static final String ACTION="payment.supplement";
    private final Data db;
    private final Writes writes;
    private final OrderViews views;
    private final SettlementActions orders;
    private final RefundSummaries summaries;
    private final SupplementalProof proof;

    SupplementalPayments(Data db,Writes writes,OrderViews views,SettlementActions orders,
                         RefundSummaries summaries,SupplementalProof proof) {
        this.db=db;
        this.writes=writes;
        this.views=views;
        this.orders=orders;
        this.summaries=summaries;
        this.proof=proof;
    }

    public record Input(String version,String reference,String evidence,BigDecimal amount,Instant occurred,
                        String reason,Writes.CanonicalRequest canonical) {}

    public static Input parse(JsonNode body,String key) {
        fields(body,"order_amount_version","verified_fact_ref","payment_splits","payment_occurred_at","audit_reason");
        Writes.validateKey(key);
        String version=version(body,"order_amount_version"), ref=text(body,"verified_fact_ref",191);
        String when=text(body,"payment_occurred_at",64);
        if (!when.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})"))
            throw Fault.bad();
        Instant occurred=instant(when);
        if (utc(occurred).getYear()<1000||utc(occurred).getYear()>9999) throw Fault.bad();
        var splits=body.path("payment_splits");
        if (!splits.isArray()||splits.size()!=1) throw Fault.bad();
        var tender=splits.get(0);
        fields(tender,"payment_method","payment_amount","external_collection_id");
        if (!"cash".equals(text(tender,"payment_method",16))) throw Fault.bad();
        var amount=positiveMoney(tender,"payment_amount");
        String evidence=version(tender,"external_collection_id"), reason=reason(body,"audit_reason");
        var canonical=(ObjectNode)body.deepCopy();
        canonical.put("payment_occurred_at",occurred.toString()).put("audit_reason",reason);
        return new Input(version,ref,evidence,amount,occurred,reason,
                Writes.CanonicalRequest.withReason(canonical, body, "audit_reason").canonicalOnly());
    }

    public Map<String,Object> record(Actor a,String order,String batch,Input in,String key,String request) {
        String store=a.store();
        // Same root/batch write-lock order as original settlement and refund. Historical
        // reference and readback are evaluated under these locks, before any ledger write.
        var original=orders.lockOrder(store,order);
        orders.lockSettlement(store,order,batch);
        var replay=writes.readOnlyDerivedStaffReplay(a,store,ACTION,batch,key,in.canonical(),"payment_record",
                (payment,receipt)->exactReceipt(a,order,batch,in,payment,receipt));
        if (replay.isPresent()) return replay.get();
        if (!db.rows("""
                SELECT 1 FROM idempotency_record WHERE scope_kind='store' AND scope_id=?
                  AND actor_kind='staff' AND actor_id=? AND action_key=? AND idempotency_key=?
                """,store,a.staff(),ACTION+"."+batch,key).isEmpty()) throw RefundSummaries.missingSource();
        SettlementActions.checkVersion(original,in.version());

        var before=views.staffSettlement(store,order,batch);
        if (!"paid".equals(before.get("settlement_status"))) throw new Fault(409,"STATE_CONFLICT");
        Instant now=db.now();
        if (in.occurred().isAfter(now)) throw Fault.bad();

        BigDecimal verified=proof.current(store,order,batch,in.reference());
        proof.receipt(store,order,batch,in.evidence(),"cash",in.amount(),in.occurred(),true);
        // Independent evidence lock serializes every key/operator. This applies to all
        // existing allocations, not just those recorded by the new handler.
        if (!db.rows("""
                SELECT payment_split_id FROM payment_split
                WHERE store_id=? AND external_collection_id=? ORDER BY payment_split_id LIMIT 1
                """,store,in.evidence()).isEmpty()) throw new Fault(409,"STATE_CONFLICT");

        summaries.settlement(a,order,batch); // Validate the original first settlement, exact ledger and all posted history.
        var paid=db.one("""
                SELECT COALESCE(SUM(total_payment_amount),0.00) paid
                FROM payment_record WHERE store_id=? AND order_id=? AND settlement_id=?
                """,store,order,batch);
        // This is a late entry, not an invented occurrence time. Its own verified
        // receipt supplies the timestamp, even when entered out of chronological order.
        // Refunds never recreate missing receivables or receipt allocation capacity.
        if (((BigDecimal)paid.get("paid")).add(in.amount()).compareTo(verified)>0)
            throw new Fault(409,"RECEIVABLE_AMOUNT_CONFLICT");

        return writes.recorded(a,store,ACTION,batch,key,in.canonical(),request,in.reason(),"payment_record",
                map("settlement",before,"verified_fact_ref",in.reference(),"external_collection_id",in.evidence()),
                result->(String)result.get("payment_record_id"),()-> {
                    requireOne(db.write("""
                            INSERT INTO payment_record(store_id,order_id,settlement_id,customer_id,record_kind,
                              total_payment_amount,payment_occurred_at,payment_confirmed_at,
                              payment_confirmed_by_staff_id,verified_fact_ref)
                            VALUES(?,?,?,?,'supplement_collection',?,?,?,?,?)
                            """,store,order,batch,original.get("customer_id"),in.amount(),utc(in.occurred()),
                            utc(now),a.staff(),in.reference()));
                    String payment=db.lastId();
                    requireOne(db.write("""
                            INSERT INTO payment_split(store_id,settlement_id,payment_record_id,customer_id,split_slot,
                              payment_method,payment_amount,external_collection_id)
                            VALUES(?,?,?,?,1,'cash',?,?)
                            """,store,batch,payment,original.get("customer_id"),in.amount(),in.evidence()));
                    orders.advance(store,order);
                    return map("payment_record_id",payment,"settlement",views.staffSettlement(store,order,batch));
                },ignored->{});
    }

    private static void requireOne(int rows) {
        if (rows!=1) throw Fault.unavailable();
    }

    private boolean exactReceipt(Actor a,String order,String batch,Input in,String payment,Map<String,Object> receipt) {
        if (!payment.equals(receipt.get("payment_record_id")) ||
                !(receipt.get("settlement") instanceof Map<?,?> saved) ||
                !Objects.equals(order,saved.get("order_id")) || !Objects.equals(batch,saved.get("settlement_id"))) return false;
        return !db.rows("""
                SELECT p.payment_record_id FROM payment_record p JOIN payment_split s
                  ON s.store_id=p.store_id AND s.settlement_id=p.settlement_id
                  AND s.payment_record_id=p.payment_record_id AND s.customer_scope_id=p.customer_scope_id
                WHERE p.store_id=? AND p.order_id=? AND p.settlement_id=? AND p.payment_record_id=?
                  AND p.record_kind='supplement_collection' AND p.payment_confirmed_by_staff_id=?
                  AND BINARY p.verified_fact_ref=? AND p.total_payment_amount=? AND p.payment_occurred_at=?
                  AND s.split_slot=1 AND s.payment_method='cash' AND s.external_collection_id=?
                  AND s.payment_amount=p.total_payment_amount
                  AND NOT EXISTS (SELECT 1 FROM payment_split other WHERE other.store_id=p.store_id
                    AND other.settlement_id=p.settlement_id AND other.payment_record_id=p.payment_record_id
                    AND other.payment_split_id<>s.payment_split_id)
                """,a.store(),order,batch,payment,a.staff(),in.reference(),in.amount(),utc(in.occurred()),in.evidence()).isEmpty();
    }
}
