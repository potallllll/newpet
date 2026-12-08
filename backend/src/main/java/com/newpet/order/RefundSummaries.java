package com.newpet.order;

import static com.newpet.core.Data.map;

import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.springframework.stereotype.Component;

/** Read models only. The controller opens one consistent transaction for authentication,
 * scope checks, figures and history. Nothing here reserves a coupon or extends a session. */
@Component
public class RefundSummaries {
    private static final BigDecimal ZERO = new BigDecimal("0.00");
    private static final String SOURCE_MESSAGE = "暂无法核对原记录，暂不能办理退款。请核对原订单或充值记录后再试。";
    private static final List<String> METHODS = List.of("wallet", "wechat", "alipay", "cash", "other");
    private final Data db;
    private final Pages pages;

    RefundSummaries(Data db, Pages pages) {
        this.db = db;
        this.pages = pages;
    }

    public static Fault missingSource() {
        return new Fault(409, "STATE_CONFLICT", SOURCE_MESSAGE);
    }

    private static void verify(boolean condition) {
        if (!condition) throw missingSource();
    }

    private static BigDecimal amount(Map<String,Object> row, String key) {
        Object value = row.get(key);
        verify(value instanceof BigDecimal);
        return (BigDecimal) value;
    }

    private static String formatted(BigDecimal value) {
        return value.setScale(2, RoundingMode.UNNECESSARY).toPlainString();
    }

    private static boolean same(BigDecimal a, BigDecimal b) {
        return a.compareTo(b) == 0;
    }

    private static boolean flag(Map<String,Object> row,String key) {
        return ((Number) row.get(key)).longValue() != 0;
    }

    private Map<String,Object> batch(Actor actor,String order,String settlement) {
        return db.one("""
                SELECT CAST(o.order_amount_version AS CHAR) version,s.settlement_status status,
                       s.final_receivable_amount final_amount
                FROM order_settlement s JOIN consumption_order o ON o.store_id=s.store_id AND o.order_id=s.order_id
                WHERE s.store_id=? AND s.order_id=? AND s.settlement_id=?
                """,actor.store(),order,settlement);
    }

    public void scopeSettlement(Actor actor,String order,String settlement) {
        batch(actor,order,settlement);
    }

    private Map<String,Object> topUp(Actor actor,String customer,String recharge) {
        return db.one("""
                SELECT CAST(w.wallet_account_id AS CHAR) wallet,CAST(w.row_version AS CHAR) version,
                       w.principal_balance,w.bonus_balance,r.recharge_paid_amount,r.recharge_bonus_amount
                FROM wallet_recharge r JOIN wallet_account w ON w.store_id=r.store_id AND w.wallet_account_id=r.wallet_account_id
                JOIN store_customer c ON c.store_id=w.store_id AND c.customer_id=w.customer_id
                WHERE r.store_id=? AND w.customer_id=? AND r.recharge_id=?
                """,actor.store(),customer,recharge);
    }

    public void scopeRecharge(Actor actor,String customer,String recharge) {
        topUp(actor,customer,recharge);
    }

    public Map<String,Object> settlement(Actor actor,String order,String settlement) {
        String store=actor.store();
        var batch=batch(actor,order,settlement);
        var headers=db.rows("""
                SELECT CAST(payment_record_id AS CHAR) payment,record_kind,total_payment_amount FROM payment_record
                WHERE store_id=? AND order_id=? AND settlement_id=? LIMIT 2
                """,store,order,settlement);
        var channels=new ArrayList<Map<String,Object>>();
        BigDecimal refundable=ZERO;
        if (!"paid".equals(batch.get("status"))) {
            // A known waiver, cancellation, or unpaid batch is different from a paid batch with missing sources.
            verify(headers.isEmpty() && db.rows("""
                    SELECT 1 FROM refund_record WHERE store_id=? AND order_id=? AND settlement_id=? LIMIT 1
                    """,store,order,settlement).isEmpty());
        } else {
            verify(headers.size()==1 && "initial_settlement".equals(headers.getFirst().get("record_kind")));
            var header=headers.getFirst();
            String payment=(String)header.get("payment");
            BigDecimal paid=amount(header,"total_payment_amount");
            verify(same(paid,amount(batch,"final_amount")) && paid.signum()>0);

            // Reject a missing allocation or a refund header not accounted for by its original splits.
            verify(db.rows("""
                    SELECT f.refund_record_id FROM refund_record f LEFT JOIN refund_allocation a
                      ON a.store_id=f.store_id AND a.settlement_id=f.settlement_id AND a.refund_record_id=f.refund_record_id
                    WHERE f.store_id=? AND f.order_id=? AND f.settlement_id=?
                    GROUP BY f.refund_record_id,f.refund_requested_amount
                    HAVING COUNT(a.refund_allocation_id)=0 OR SUM(a.refund_method_amount)<>f.refund_requested_amount LIMIT 1
                    """,store,order,settlement).isEmpty());
            var splits=db.rows("""
                    SELECT s.payment_method method,s.payment_amount paid,s.wallet_principal_part principal,
                           s.wallet_bonus_part bonus,CAST(s.wallet_account_id AS CHAR) wallet,
                           CAST(s.external_collection_id AS CHAR) external_id,
                           COALESCE(SUM(a.refund_method_amount),0) returned,
                           COALESCE(SUM(a.principal_refund),0) returned_principal,
                           COALESCE(SUM(a.bonus_refund),0) returned_bonus
                    FROM payment_split s LEFT JOIN refund_allocation a ON a.store_id=s.store_id
                      AND a.settlement_id=s.settlement_id AND a.payment_split_id=s.payment_split_id AND a.refund_method=s.payment_method
                    WHERE s.store_id=? AND s.settlement_id=? AND s.payment_record_id=?
                    GROUP BY s.payment_split_id
                    """,store,settlement,payment);
            verify(!splits.isEmpty() && splits.size()<=2); // one C1 payment, up to two actual tenders
            BigDecimal summed=ZERO;
            for (String method:METHODS) {
                for (var split:splits) {
                    if (!method.equals(split.get("method"))) continue;
                    BigDecimal original=amount(split,"paid"),returned=amount(split,"returned"),left=original.subtract(returned);
                    verify(original.signum()>0 && returned.signum()>=0 && left.signum()>=0);
                    verify(split.get("external_id")==null); // verified external shared collection belongs to C2
                    if ("wallet".equals(method)) {
                        verify(amount(split,"returned_principal").compareTo(amount(split,"principal"))<=0
                                && amount(split,"returned_bonus").compareTo(amount(split,"bonus"))<=0);
                        verifyWalletTender(store,settlement,payment,split);
                    }
                    channels.add(map("payment_method",method,"paid_amount",formatted(original),
                            "refunded_amount",formatted(returned),"remaining_refundable_amount",formatted(left)));
                    summed=summed.add(original); refundable=refundable.add(left);
                }
            }
            verify(channels.size()==splits.size() && same(summed,paid));
            if (splits.stream().noneMatch(s -> "wallet".equals(s.get("method")))) {
                verify(db.rows("""
                        SELECT 1 FROM wallet_ledger WHERE store_id=? AND event_kind='consumption' AND fact_id=? LIMIT 1
                        """,store,payment).isEmpty());
            }
            verify(db.rows("""
                    SELECT 1 FROM refund_record f JOIN wallet_ledger l
                      ON l.store_id=f.store_id AND l.event_kind='consumption_refund' AND l.fact_id=f.refund_record_id
                    WHERE f.store_id=? AND f.order_id=? AND f.settlement_id=? AND NOT EXISTS (
                      SELECT 1 FROM refund_allocation a WHERE a.store_id=f.store_id AND a.settlement_id=f.settlement_id
                        AND a.refund_record_id=f.refund_record_id AND a.refund_method='wallet') LIMIT 1
                    """,store,order,settlement).isEmpty());
        }
        return map("order_id",order,"settlement_id",settlement,"order_amount_version",batch.get("version"),
                "settlement_status",batch.get("status"),"total_refundable_amount",formatted(refundable),"channels",channels);
    }

    private void verifyWalletTender(String store,String settlement,String payment,Map<String,Object> split) {
        String wallet=(String)split.get("wallet");
        // A wallet payment is an immutable debit against this wallet, not its current balance.
        var original=db.rows("""
                SELECT l.principal_delta,l.bonus_delta,COALESCE(SUM(a.delta_amount),0) edge_bonus,
                       COALESCE(SUM(IF(a.delta_amount>0,1,0)),0) wrong_sign
                FROM wallet_ledger l LEFT JOIN wallet_bonus_allocation a ON a.store_id=l.store_id
                  AND a.wallet_account_id=l.wallet_account_id AND a.balance_ledger_id=l.balance_ledger_id
                WHERE l.store_id=? AND l.wallet_account_id=? AND l.event_kind='consumption' AND l.fact_id=?
                GROUP BY l.balance_ledger_id
                """,store,wallet,payment);
        verify(original.size()==1);
        var l=original.getFirst();
        verify(same(amount(split,"principal"),amount(l,"principal_delta").negate())
                && same(amount(split,"bonus"),amount(l,"bonus_delta").negate())
                && same(amount(l,"edge_bonus"),amount(l,"bonus_delta")) && !flag(l,"wrong_sign"));
        // A negative gift edge must point back to an actual gift credit for that very recharge.
        verify(db.rows("""
                SELECT 1 FROM wallet_ledger d JOIN wallet_bonus_allocation e ON e.store_id=d.store_id
                  AND e.wallet_account_id=d.wallet_account_id AND e.balance_ledger_id=d.balance_ledger_id
                JOIN wallet_recharge r ON r.store_id=e.store_id AND r.wallet_account_id=e.wallet_account_id AND r.recharge_id=e.recharge_id
                LEFT JOIN wallet_ledger c ON c.store_id=r.store_id AND c.wallet_account_id=r.wallet_account_id
                  AND c.event_kind='recharge' AND c.fact_id=r.recharge_id
                LEFT JOIN wallet_bonus_allocation g ON g.store_id=r.store_id AND g.wallet_account_id=r.wallet_account_id
                  AND g.recharge_id=r.recharge_id AND g.balance_ledger_id=c.balance_ledger_id
                WHERE d.store_id=? AND d.wallet_account_id=? AND d.event_kind='consumption' AND d.fact_id=?
                  AND (c.balance_ledger_id IS NULL OR c.principal_delta<>r.recharge_paid_amount
                    OR c.bonus_delta<>r.recharge_bonus_amount OR g.delta_amount IS NULL OR g.delta_amount<>c.bonus_delta
                    OR -e.delta_amount>g.delta_amount) LIMIT 1
                """,store,wallet,payment).isEmpty());
        // There is at most one wallet tender in a C1 original payment. Each actual wallet refund
        // must have its own matching credit, including its real gift-source edges where nonzero.
        verify(db.rows("""
                SELECT a.refund_record_id FROM refund_allocation a
                LEFT JOIN wallet_ledger l ON l.store_id=a.store_id AND l.wallet_account_id=?
                  AND l.event_kind='consumption_refund' AND l.fact_id=a.refund_record_id
                LEFT JOIN wallet_bonus_allocation e ON e.store_id=l.store_id AND e.wallet_account_id=l.wallet_account_id
                  AND e.balance_ledger_id=l.balance_ledger_id
                WHERE a.store_id=? AND a.settlement_id=? AND a.refund_method='wallet'
                GROUP BY a.refund_record_id,a.principal_refund,a.bonus_refund,l.balance_ledger_id,l.principal_delta,l.bonus_delta
                HAVING l.balance_ledger_id IS NULL OR l.principal_delta<>a.principal_refund OR l.bonus_delta<>a.bonus_refund
                   OR COALESCE(SUM(e.delta_amount),0)<>a.bonus_refund OR MIN(e.delta_amount)<0 LIMIT 1
                """,wallet,store,settlement).isEmpty());
        verify(db.rows("""
                SELECT e.recharge_id FROM wallet_bonus_allocation e JOIN wallet_ledger l
                  ON l.store_id=e.store_id AND l.wallet_account_id=e.wallet_account_id AND l.balance_ledger_id=e.balance_ledger_id
                JOIN refund_record f ON f.store_id=l.store_id AND f.refund_record_id=l.fact_id AND f.settlement_id=?
                LEFT JOIN wallet_ledger o ON o.store_id=l.store_id AND o.wallet_account_id=l.wallet_account_id
                  AND o.event_kind='consumption' AND o.fact_id=?
                LEFT JOIN wallet_bonus_allocation d ON d.store_id=o.store_id AND d.wallet_account_id=o.wallet_account_id
                  AND d.balance_ledger_id=o.balance_ledger_id AND d.recharge_id=e.recharge_id
                WHERE e.store_id=? AND e.wallet_account_id=? AND l.event_kind='consumption_refund'
                GROUP BY e.recharge_id,d.delta_amount HAVING d.delta_amount IS NULL OR SUM(e.delta_amount)>-d.delta_amount LIMIT 1
                """,settlement,payment,store,wallet).isEmpty());
    }

    public Map<String,Object> recharge(Actor actor,String customer,String recharge,String cursor,Integer limit) {
        String store=actor.store();
        var original=topUp(actor,customer,recharge); // conceal other customers/stores before evaluating cursors
        String wallet=(String)original.get("wallet");
        String scope="staff-recharge-refund-v1/"+store+"/"+actor.staff()+"/"+customer+"/"+recharge;
        int size=pages.size(limit);
        String after=pages.after(cursor,scope);
        BigDecimal paid=amount(original,"recharge_paid_amount"),bonus=amount(original,"recharge_bonus_amount");
        var source=db.rows("""
                SELECT l.principal_delta,l.bonus_delta,COALESCE(SUM(a.delta_amount),0) sourced
                FROM wallet_ledger l LEFT JOIN wallet_bonus_allocation a ON a.store_id=l.store_id
                  AND a.wallet_account_id=l.wallet_account_id AND a.balance_ledger_id=l.balance_ledger_id AND a.recharge_id=l.fact_id
                WHERE l.store_id=? AND l.wallet_account_id=? AND l.event_kind='recharge' AND l.fact_id=?
                GROUP BY l.balance_ledger_id
                """,store,wallet,recharge);
        verify(source.size()==1 && same(paid,amount(source.getFirst(),"principal_delta"))
                && same(bonus,amount(source.getFirst(),"bonus_delta")) && same(bonus,amount(source.getFirst(),"sourced")));
        verifyWalletEvidence(store,wallet,amount(original,"principal_balance"),amount(original,"bonus_balance"));
        var historyTotals=db.one("""
                SELECT COALESCE(SUM(r.returned_principal),0) returned, COALESCE(SUM(r.recalled_bonus),0) recalled,
                       COALESCE(SUM(IF(r.refund_mode='owner_manual',1,0)),0) manual,
                       COALESCE(SUM(IF(l.balance_ledger_id IS NULL OR l.principal_delta<>-r.returned_principal
                           OR l.bonus_delta<>-r.recalled_bonus OR l.occurred_at<>r.occurred_at OR l.created_at<>r.created_at,
                           1,0)),0) missing
                FROM wallet_recharge_refund r LEFT JOIN wallet_ledger l ON l.store_id=r.store_id AND l.wallet_account_id=r.wallet_account_id
                  AND l.event_kind='recharge_refund' AND l.fact_id=r.recharge_refund_id
                WHERE r.store_id=? AND r.wallet_account_id=? AND r.recharge_id=?
                """,store,wallet,recharge);
        BigDecimal returned=amount(historyTotals,"returned"),recalled=amount(historyTotals,"recalled"),left=paid.subtract(returned);
        verify(!flag(historyTotals,"missing") && left.signum()>=0 && recalled.compareTo(bonus)<=0);
        var gifts=db.one("""
                SELECT COALESCE(SUM(a.delta_amount),0) remaining,
                       COALESCE(SUM(IF(l.event_kind='consumption' AND a.delta_amount<0,1,0)),0) used
                FROM wallet_bonus_allocation a JOIN wallet_ledger l ON l.store_id=a.store_id AND l.wallet_account_id=a.wallet_account_id
                  AND l.balance_ledger_id=a.balance_ledger_id
                WHERE a.store_id=? AND a.wallet_account_id=? AND a.recharge_id=?
                """,store,wallet,recharge);
        BigDecimal giftLeft=amount(gifts,"remaining");
        verify(giftLeft.signum()>=0 && giftLeft.compareTo(bonus.subtract(recalled))<=0);
        boolean usedBonus=flag(gifts,"used");
        var coupons=db.one("""
                SELECT COUNT(u.coupon_instance_id) used,
                       COALESCE(SUM(IF(k.coupon_instance_id IS NOT NULL AND u.coupon_instance_id IS NULL
                                               AND c.removed_at IS NULL,1,0)),0) locked
                FROM coupon_instance c LEFT JOIN coupon_redemption u ON u.store_id=c.store_id AND u.customer_id=c.customer_id
                  AND u.coupon_instance_id=c.coupon_instance_id
                LEFT JOIN coupon_settlement_lock k ON k.store_id=c.store_id AND k.customer_id=c.customer_id
                  AND k.coupon_instance_id=c.coupon_instance_id
                WHERE c.store_id=? AND c.customer_id=? AND c.source_wallet_id=? AND c.source_recharge_id=?
                  AND c.coupon_source_type='recharge_gift'
                """,store,customer,wallet,recharge);
        boolean usedCoupon=flag(coupons,"used");
        if (!usedBonus && !usedCoupon) {
            // In standard mode the cumulative ratio uses the original principal; per-refund
            // rounding would silently lose pennies. Zero gift and zero rounded slices are valid.
            verify(!flag(historyTotals,"manual") && same(giftLeft,bonus.subtract(recalled))
                    && same(recalled,bonus.multiply(returned).divide(paid,2,RoundingMode.HALF_UP)));
        }
        var history=db.rows("""
                SELECT CAST(recharge_refund_id AS CHAR) recharge_refund_id,returned_principal,recalled_bonus,
                       refund_mode,occurred_at,created_at FROM wallet_recharge_refund r
                WHERE store_id=? AND wallet_account_id=? AND recharge_id=? AND r.recharge_refund_id>CAST(? AS UNSIGNED)
                ORDER BY r.recharge_refund_id ASC LIMIT ?
                """,store,wallet,recharge,after,size+1);
        for (var item:history) {
            item.put("returned_principal",formatted(amount(item,"returned_principal")));
            item.put("recalled_bonus",formatted(amount(item,"recalled_bonus")));
        }
        var page=pages.page(history,"recharge_refund_id",size,scope);
        return map("customer_id",customer,"recharge_id",recharge,"row_version",original.get("version"),
                "recharge_paid_amount",formatted(paid),"recharge_bonus_amount",formatted(bonus),
                "cumulative_returned_principal",formatted(returned),"cumulative_recalled_bonus",formatted(recalled),
                "recharge_remaining_principal",formatted(left),
                "max_refundable_principal",formatted(left.min(amount(original,"principal_balance"))),
                "bonus_ever_used",usedBonus,"gift_coupon_ever_used",usedCoupon,
                "final_refund_blocked_by_coupon_lock",left.signum()>0 && !usedBonus && !usedCoupon && flag(coupons,"locked"),
                "refunds",page.get("items"),"next_cursor",page.get("next_cursor"));
    }

    /** The wallet is shared by many original recharges. A missing consumption allocation cannot
     * safely be classified as "this gift was never used" just because no edge was found. Reconcile
     * the scoped wallet movements with actual source facts and all their edges before answering. */
    public void verifyWalletEvidence(String store,String wallet,BigDecimal principal,BigDecimal bonus) {
        var totals=db.one("""
                SELECT COALESCE(SUM(principal_delta),0) p,COALESCE(SUM(bonus_delta),0) b FROM wallet_ledger
                WHERE store_id=? AND wallet_account_id=?
                """,store,wallet);
        verify(same(amount(totals,"p"),principal) && same(amount(totals,"b"),bonus));
        // Check each gift source as well as the wallet total: conflicting amounts must fail as missing proof.
        verify(db.rows("""
                SELECT r.recharge_id FROM wallet_recharge r LEFT JOIN wallet_bonus_allocation a
                  ON a.store_id=r.store_id AND a.wallet_account_id=r.wallet_account_id AND a.recharge_id=r.recharge_id
                WHERE r.store_id=? AND r.wallet_account_id=?
                GROUP BY r.recharge_id,r.recharge_bonus_amount
                HAVING COALESCE(SUM(a.delta_amount),0)<0 OR COALESCE(SUM(a.delta_amount),0)>r.recharge_bonus_amount
                LIMIT 1
                """,store,wallet).isEmpty());
        // Check each movement rather than a net total: an omitted debit must not cancel an omitted credit.
        verify(db.rows("""
                SELECT l.balance_ledger_id FROM wallet_ledger l LEFT JOIN wallet_bonus_allocation a
                  ON a.store_id=l.store_id AND a.wallet_account_id=l.wallet_account_id AND a.balance_ledger_id=l.balance_ledger_id
                LEFT JOIN wallet_recharge_refund r ON l.event_kind='recharge_refund' AND r.store_id=l.store_id
                  AND r.wallet_account_id=l.wallet_account_id AND r.recharge_refund_id=l.fact_id
                WHERE l.store_id=? AND l.wallet_account_id=?
                GROUP BY l.balance_ledger_id,l.bonus_delta
                HAVING COALESCE(SUM(a.delta_amount),0)<>l.bonus_delta
                   OR SUM(IF(a.delta_amount IS NOT NULL AND
                          (SIGN(a.delta_amount)<>SIGN(l.bonus_delta)
                           OR (l.event_kind='recharge' AND l.fact_id<>a.recharge_id)
                           OR (l.event_kind='recharge_refund' AND NOT (a.recharge_id <=> r.recharge_id))),1,0))>0
                LIMIT 1
                """,store,wallet).isEmpty());
        // Both directions matter: two equal and opposite book entries can be absent while
        // aggregate balances still agree. Bind all business facts to this one store and wallet.
        // V001 guarantees a unique wallet ledger (store_id,event_kind,fact_id), one tender per
        // payment/method, and unique recharge/refund PKs; the wallet refund legs aggregate by fact.
        verify(db.rows("""
                WITH expected AS (
                  SELECT 'recharge' event_kind,r.recharge_id fact_id,r.recharge_paid_amount principal_delta,
                    r.recharge_bonus_amount bonus_delta,NULL occurred_at,NULL created_at
                  FROM wallet_recharge r WHERE r.store_id=? AND r.wallet_account_id=?
                  UNION ALL
                  SELECT 'recharge_refund',r.recharge_refund_id,-r.returned_principal,-r.recalled_bonus,
                    r.occurred_at,r.created_at
                  FROM wallet_recharge_refund r WHERE r.store_id=? AND r.wallet_account_id=?
                  UNION ALL
                  SELECT 'consumption',s.payment_record_id,-s.wallet_principal_part,-s.wallet_bonus_part,NULL,NULL
                  FROM payment_split s WHERE s.store_id=? AND s.wallet_account_id=? AND s.payment_method='wallet'
                  UNION ALL
                  SELECT 'consumption_refund',a.refund_record_id,SUM(a.principal_refund),SUM(a.bonus_refund),NULL,NULL
                  FROM refund_allocation a JOIN payment_split p ON p.store_id=a.store_id AND p.settlement_id=a.settlement_id
                    AND p.payment_split_id=a.payment_split_id AND p.payment_method=a.refund_method
                  WHERE p.store_id=? AND p.wallet_account_id=? AND a.refund_method='wallet'
                  GROUP BY a.refund_record_id
                ), actual AS (
                  SELECT event_kind,fact_id,principal_delta,bonus_delta,occurred_at,created_at
                  FROM wallet_ledger WHERE store_id=? AND wallet_account_id=?
                )
                SELECT e.fact_id FROM expected e LEFT JOIN actual l
                  ON l.event_kind=e.event_kind AND l.fact_id=e.fact_id
                WHERE l.fact_id IS NULL OR l.principal_delta<>e.principal_delta OR l.bonus_delta<>e.bonus_delta
                  OR (e.event_kind='recharge_refund' AND (l.occurred_at<>e.occurred_at OR l.created_at<>e.created_at))
                UNION ALL
                SELECT l.fact_id FROM actual l LEFT JOIN expected e ON l.event_kind=e.event_kind AND l.fact_id=e.fact_id
                WHERE e.fact_id IS NULL
                LIMIT 1
                """,store,wallet,store,wallet,store,wallet,store,wallet,store,wallet).isEmpty());
    }
}
