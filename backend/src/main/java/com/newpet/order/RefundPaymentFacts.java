package com.newpet.order;

import static com.newpet.wallet.RefundWalletPosting.ZERO;

import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

/** Complete, transaction-local provenance of the original settlement. Never infer a source
 * from a channel total, a current wallet balance or the order's current list price. */
@Component
class RefundPaymentFacts {
    private final Data db;
    private final SupplementalProof proof;
    RefundPaymentFacts(Data db,SupplementalProof proof) { this.db=db; this.proof=proof; }

    static final List<String> METHODS=List.of("wallet","wechat","alipay","cash","other");
    static void require(boolean valid) { if (!valid) throw RefundSummaries.missingSource(); }
    private static BigDecimal money(Map<String,Object> row,String name) {
        require(row.get(name) instanceof BigDecimal);
        return (BigDecimal)row.get(name);
    }
    private static boolean eq(BigDecimal a,BigDecimal b) { return a.compareTo(b)==0; }
    private static String str(Map<String,Object> row,String key) { return (String)row.get(key); }
    private static Instant when(Map<String,Object> row,String key) {
        require(row.get(key) instanceof String);
        return Instant.parse(str(row,key));
    }

    record Split(String id,String method,String wallet,Instant occurred,BigDecimal gross,
                 BigDecimal remaining,BigDecimal principalLeft,BigDecimal bonusLeft) {}

    record Batch(List<Split> splits,Map<String,LinkedHashMap<String,BigDecimal>> giftSources) {
        void checkCapacity(Map<String,BigDecimal> requested) {
            for (var entry:requested.entrySet()) {
                var available=splits.stream().filter(s->s.method().equals(entry.getKey()))
                        .map(Split::remaining).reduce(ZERO,BigDecimal::add);
                if (entry.getValue().compareTo(available)>0) throw new Fault(422,"REFUND_LIMIT_EXCEEDED");
            }
        }
        // giftSources is private to this read of the batch: consume only in-memory unreturned
        // edges, in original recharge posting order. The caller commits all resulting rows atomically.
        Map<String,BigDecimal> giftsFor(Map<String,BigDecimal> splitBonuses) {
            var gifts=new LinkedHashMap<String,BigDecimal>();
            for (var leg:splitBonuses.entrySet()) take(giftSources.get(leg.getKey()),leg.getValue(),gifts);
            return gifts;
        }
    }

    Batch inspect(String store,String order,String settlement,boolean paid,BigDecimal locked) {
        var headers=db.rows("""
                SELECT CAST(payment_record_id AS CHAR) payment,record_kind,verified_fact_ref,total_payment_amount,
                       payment_occurred_at,CAST(customer_scope_id AS CHAR) customer FROM payment_record
                WHERE store_id=? AND order_id=? AND settlement_id=? ORDER BY payment_record_id
                """,store,order,settlement);
        var history=db.rows("""
                SELECT CAST(f.refund_record_id AS CHAR) refund,f.refund_requested_amount,f.refunded_at,
                       CAST(a.payment_split_id AS CHAR) split,a.refund_method,a.refund_method_amount,
                       a.principal_refund,a.bonus_refund,CAST(l.balance_ledger_id AS CHAR) credit,
                       CAST(l.wallet_account_id AS CHAR) wallet,l.principal_delta,l.bonus_delta,l.occurred_at
                FROM refund_record f LEFT JOIN refund_allocation a ON a.store_id=f.store_id
                  AND a.settlement_id=f.settlement_id AND a.refund_record_id=f.refund_record_id
                LEFT JOIN wallet_ledger l ON l.store_id=f.store_id AND l.event_kind='consumption_refund'
                  AND l.fact_id=f.refund_record_id
                WHERE f.store_id=? AND f.order_id=? AND f.settlement_id=?
                ORDER BY f.refund_record_id,a.payment_split_id
                """,store,order,settlement);
        var splits=new LinkedHashMap<String,Split>();
        var giftSources=new HashMap<String,LinkedHashMap<String,BigDecimal>>();
        if (!paid) {
            require(headers.isEmpty() && history.isEmpty());
            return new Batch(List.of(),giftSources);
        }
        require(!headers.isEmpty());
        BigDecimal collected=ZERO;
        boolean first=true;
        for (var h:headers) {
            boolean initial="initial_settlement".equals(h.get("record_kind"));
            require(first==initial);
            first=false;
            String payment=str(h,"payment");
            BigDecimal headerAmount=money(h,"total_payment_amount");
            collected=collected.add(headerAmount);
            if (initial) require(locked!=null && eq(locked,headerAmount));
            else require("supplement_collection".equals(h.get("record_kind")) &&
                    collected.compareTo(proof.historical(store,order,settlement,str(h,"verified_fact_ref")))<=0);
            var tenders=db.rows("""
                    SELECT CAST(s.payment_split_id AS CHAR) id,s.payment_method method,s.payment_amount gross,
                           s.wallet_principal_part principal,s.wallet_bonus_part bonus,CAST(s.wallet_account_id AS CHAR) wallet,
                           CAST(s.external_collection_id AS CHAR) external_id,CAST(s.customer_scope_id AS CHAR) customer
                    FROM payment_split s WHERE s.store_id=? AND s.settlement_id=? AND s.payment_record_id=?
                    ORDER BY s.payment_split_id
                    """,store,settlement,payment);
            require(!tenders.isEmpty() && tenders.size()<=2);
            var debits=db.rows("""
                    SELECT CAST(balance_ledger_id AS CHAR) ledger,CAST(wallet_account_id AS CHAR) wallet,
                           principal_delta,bonus_delta,occurred_at FROM wallet_ledger
                    WHERE store_id=? AND event_kind='consumption' AND fact_id=?
                    """,store,payment);
            var seen=new HashSet<String>();
            BigDecimal sum=ZERO;
            for (var t:tenders) {
                String id=str(t,"id"), method=str(t,"method"), wallet=str(t,"wallet"), external=str(t,"external_id");
                BigDecimal gross=money(t,"gross"),p=money(t,"principal"),b=money(t,"bonus");
                require(METHODS.contains(method) && seen.add(method) && gross.signum()>0 &&
                        Objects.equals(h.get("customer"),t.get("customer")));
                Instant occurred=when(h,"payment_occurred_at");
                if ("wallet".equals(method)) {
                    require(external==null && wallet!=null && p.signum()>=0 && b.signum()>=0 && eq(gross,p.add(b))
                            && debits.size()==1 && wallet.equals(debits.getFirst().get("wallet")));
                    var debit=debits.getFirst();
                    require(eq(p,money(debit,"principal_delta").negate()) && eq(b,money(debit,"bonus_delta").negate()));
                    occurred=when(debit,"occurred_at");
                    var original=edges(store,wallet,str(debit,"ledger"),false);
                    require(eq(b,original.values().stream().reduce(ZERO,BigDecimal::add)));
                    giftSources.put(id,original);
                } else {
                    require(wallet==null && p.signum()==0 && b.signum()==0);
                    if (initial) require(external==null); // the frozen original C1 settlement
                    else {
                        proof.receipt(store,order,settlement,external,method,gross,occurred,false);
                        require(((Number)db.one("""
                                SELECT COUNT(*) n FROM payment_split WHERE store_id=? AND external_collection_id=?
                                """,store,external).get("n")).longValue()==1);
                    }
                }
                sum=sum.add(gross);
                require(splits.put(id,new Split(id,method,wallet,occurred,gross,gross,p,b))==null);
            }
            require(eq(sum,headerAmount) && (seen.contains("wallet") || debits.isEmpty()));
        }
        // Read every historical refund once, and attribute it to its actual source split(s).
        for (var refund:groups(history,"refund").values()) reconcileRefund(store,refund,splits,giftSources);
        return new Batch(List.copyOf(splits.values()),giftSources);
    }

    private void reconcileRefund(String store,List<Map<String,Object>> rows,Map<String,Split> splits,
                                 Map<String,LinkedHashMap<String,BigDecimal>> giftSources) {
        var h=rows.getFirst();
        var expectedGifts=new LinkedHashMap<String,BigDecimal>();
        BigDecimal sum=ZERO,p=ZERO,b=ZERO;
        String wallet=null;
        for (var r:rows) {
            var s=splits.get(str(r,"split"));
            require(s!=null && s.method().equals(r.get("refund_method")) && !when(h,"refunded_at").isBefore(s.occurred()));
            BigDecimal amount=money(r,"refund_method_amount"),principal=money(r,"principal_refund"),bonus=money(r,"bonus_refund");
            require(amount.signum()>0 && amount.compareTo(s.remaining())<=0 &&
                    principal.signum()>=0 && principal.compareTo(s.principalLeft())<=0 &&
                    bonus.signum()>=0 && bonus.compareTo(s.bonusLeft())<=0);
            if ("wallet".equals(s.method())) {
                require(eq(amount,principal.add(bonus)) && (wallet==null || wallet.equals(s.wallet())));
                wallet=s.wallet(); p=p.add(principal); b=b.add(bonus);
                take(giftSources.get(s.id()),bonus,expectedGifts);
            } else require(principal.signum()==0 && bonus.signum()==0);
            sum=sum.add(amount);
            splits.put(s.id(),new Split(s.id(),s.method(),s.wallet(),s.occurred(),s.gross(),
                    s.remaining().subtract(amount),s.principalLeft().subtract(principal),s.bonusLeft().subtract(bonus)));
        }
        require(eq(sum,money(h,"refund_requested_amount")));
        if (wallet==null) require(h.get("credit")==null);
        else {
            require(h.get("credit")!=null && wallet.equals(h.get("wallet")) && eq(p,money(h,"principal_delta"))
                    && eq(b,money(h,"bonus_delta")) && when(h,"refunded_at").equals(when(h,"occurred_at")));
            var actual=edges(store,wallet,str(h,"credit"),true);
            require(actual.keySet().equals(expectedGifts.keySet()));
            for (var edge:actual.entrySet()) require(eq(edge.getValue(),expectedGifts.get(edge.getKey())));
        }
    }

    private static Map<String,List<Map<String,Object>>> groups(List<Map<String,Object>> rows,String key) {
        var groups=new LinkedHashMap<String,List<Map<String,Object>>>();
        for (var r:rows) groups.computeIfAbsent(str(r,key),k->new ArrayList<>()).add(r);
        return groups;
    }

    private LinkedHashMap<String,BigDecimal> edges(String store,String wallet,String ledger,boolean restoring) {
        var rows=db.rows("""
                SELECT CAST(r.recharge_id AS CHAR) recharge,a.delta_amount delta,r.recharge_paid_amount,
                       r.recharge_bonus_amount,c.principal_delta original_principal,c.bonus_delta original_bonus,
                       g.delta_amount original_edge
                FROM wallet_bonus_allocation a
                JOIN wallet_recharge r ON r.store_id=a.store_id AND r.wallet_account_id=a.wallet_account_id AND r.recharge_id=a.recharge_id
                LEFT JOIN wallet_ledger c ON c.store_id=r.store_id AND c.wallet_account_id=r.wallet_account_id
                  AND c.event_kind='recharge' AND c.fact_id=r.recharge_id
                LEFT JOIN wallet_bonus_allocation g ON g.store_id=r.store_id AND g.wallet_account_id=r.wallet_account_id
                  AND g.balance_ledger_id=c.balance_ledger_id AND g.recharge_id=r.recharge_id
                WHERE a.store_id=? AND a.wallet_account_id=? AND a.balance_ledger_id=?
                ORDER BY r.created_at,r.recharge_id
                """,store,wallet,ledger);
        var result=new LinkedHashMap<String,BigDecimal>();
        for (var r:rows) {
            BigDecimal delta=money(r,"delta"),original=money(r,"recharge_bonus_amount");
            BigDecimal value=restoring?delta:delta.negate();
            require(value.signum()>0 && value.compareTo(original)<=0 && eq(original,money(r,"original_bonus"))
                    && eq(original,money(r,"original_edge")) && eq(money(r,"recharge_paid_amount"),money(r,"original_principal")));
            require(result.put(str(r,"recharge"),value)==null);
        }
        return result;
    }

    private static void take(Map<String,BigDecimal> remaining,BigDecimal requested,Map<String,BigDecimal> result) {
        require(remaining!=null);
        for (var edge:remaining.entrySet()) {
            if (requested.signum()==0) break;
            BigDecimal amount=requested.min(edge.getValue());
            if (amount.signum()>0) {
                result.merge(edge.getKey(),amount,BigDecimal::add);
                edge.setValue(edge.getValue().subtract(amount));
                requested=requested.subtract(amount);
            }
        }
        require(requested.signum()==0);
    }
}
