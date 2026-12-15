package com.newpet.wallet;

import static com.newpet.core.Data.*;
import static com.newpet.wallet.RefundWalletPosting.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import com.newpet.order.RefundSummaries;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** Offline record of an actual original top-up refund; no external transfer. */
@Component
@Transactional(propagation = Propagation.MANDATORY)
public class RechargeRefunds {
    private static final String EVENT="wallet.recharge_refunded";
    private final Data db;
    private final Writes writes;
    private final Wallets views;
    private final RefundSummaries summaries;
    private final RefundWalletPosting posting;

    RechargeRefunds(Data db,Writes writes,Wallets views,RefundWalletPosting posting,
                    RefundSummaries summaries) {
        this.db=db; this.writes=writes; this.views=views; this.posting=posting; this.summaries=summaries;
    }

    private static BigDecimal amount(Map<String,Object> row,String key) { return (BigDecimal)row.get(key); }

    public Map<String,Object> record(Actor actor,String customer,String recharge,JsonNode input,
                                     String key,String request,boolean enabled) {
        String store=actor.store();
        fields(input,"row_version","returned_principal","wallet_change_reason","occurred_at","refund_mode");
        Writes.validateKey(key);
        String version=version(input,"row_version"), mode=text(input,"refund_mode",16);
        String reason=requiredReason(input,"wallet_change_reason");
        BigDecimal returned=positiveMoney(input,"returned_principal");
        String timestamp=text(input,"occurred_at",64);
        if (!timestamp.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})"))
            throw Fault.bad();
        Instant actual=instant(timestamp);
        if (utc(actual).getYear()<1000||utc(actual).getYear()>9999
                ||!Set.of("standard","owner_manual").contains(mode)) throw Fault.bad();
        com.fasterxml.jackson.databind.node.ObjectNode normalized = input.deepCopy();
        normalized.put("wallet_change_reason",reason).put("occurred_at",actual.toString());
        var canonical = Writes.CanonicalRequest.withReason(normalized, input, "wallet_change_reason").canonicalOnly();
        // Scope and verify the current owner permission before checking any historical receipt.
        summaries.scopeRecharge(actor,customer,recharge);
        if ("owner_manual".equals(mode)&&!"merchant_owner".equals(actor.role()))
            throw new Fault(403,"OWNER_REQUIRED_FOR_RECHARGE_REFUND");
        if (!enabled) return response(writes.readOnlyDerivedStaffReplay(actor,store,EVENT,recharge,key,canonical,
                "wallet_recharge_refund",(fact,result)->recharge.equals(result.get("recharge_id"))
                    && mode.equals(result.get("refund_mode")) && fact.equals(result.get("recharge_refund_id"))
                    && !db.rows("""
                        SELECT 1 FROM wallet_recharge_refund r JOIN wallet_account w ON w.store_id=r.store_id
                          AND w.wallet_account_id=r.wallet_account_id
                        WHERE r.store_id=? AND w.customer_id=? AND r.recharge_id=? AND r.recharge_refund_id=?
                          AND r.staff_id=? AND r.refund_mode=?
                        """,store,customer,recharge,fact,actor.staff(),mode).isEmpty()).orElseThrow(Fault::unavailable));
        // Lock in C1 wallet order. No shared wallet lock is upgraded.
        posting.lockCustomer(store,customer);
        var before=new LinkedHashMap<String,Object>();
        var receipt=writes.recorded(actor,store,EVENT,recharge,key,canonical,request,reason,"wallet_recharge_refund",
                before,r->(String)r.get("recharge_refund_id"),()->{
            var wallet=posting.lockWallet(store,customer);
            if (!version.equals(wallet.version())) throw new Fault(409,"VERSION_CONFLICT");
            var original=db.one("""
                    SELECT recharge_paid_amount,recharge_bonus_amount,occurred_at FROM wallet_recharge
                    WHERE store_id=? AND wallet_account_id=? AND recharge_id=? FOR SHARE
                    """,store,wallet.id(),recharge);
            Instant recorded=db.now(), paidAt=Instant.parse((String)original.get("occurred_at"));
            if (actual.isAfter(recorded)||actual.isBefore(paidAt)||utc(actual).getYear()<1000) throw Fault.bad();
            BigDecimal paid=amount(original,"recharge_paid_amount"), bonus=amount(original,"recharge_bonus_amount");
            var coupons=lockOriginalCoupons(wallet,recharge);
            // The same source proof as the read projection, under the wallet and coupon locks.
            summaries.recharge(actor,customer,recharge,null,1);
            boolean bonusEverUsed=!db.rows("""
                    SELECT 1 FROM wallet_bonus_allocation a JOIN wallet_ledger l ON l.store_id=a.store_id
                       AND l.wallet_account_id=a.wallet_account_id AND l.balance_ledger_id=a.balance_ledger_id
                    WHERE a.store_id=? AND a.wallet_account_id=? AND a.recharge_id=?
                       AND l.event_kind='consumption' AND a.delta_amount<0 LIMIT 1
                    """,store,wallet.id(),recharge).isEmpty();
            boolean used=bonusEverUsed || coupons.stream().anyMatch(c->c.used());
            if ("standard".equals(mode) && used) throw new Fault(409,"RECHARGE_REFUND_OWNER_MANUAL_REQUIRED");
            if ("owner_manual".equals(mode) && !used) throw new Fault(422,"RECHARGE_REFUND_MODE_INELIGIBLE");
            var sums=db.one("""
                    SELECT COALESCE(SUM(returned_principal),0) returned,COALESCE(SUM(recalled_bonus),0) recalled
                    FROM wallet_recharge_refund WHERE store_id=? AND wallet_account_id=? AND recharge_id=?
                    """,store,wallet.id(),recharge);
            BigDecimal earlier=amount(sums,"returned"), cumulative=earlier.add(returned);
            if (cumulative.compareTo(paid)>0 || returned.compareTo(wallet.principal())>0)
                throw new Fault(422,"REFUND_LIMIT_EXCEEDED");
            BigDecimal rec=ZERO;
            List<String> recalledCoupons=List.of();
            if ("standard".equals(mode)) {
                BigDecimal beforeRecall=amount(sums,"recalled");
                BigDecimal sourceBalance=amount(db.one("""
                        SELECT COALESCE(SUM(delta_amount),0) source_balance FROM wallet_bonus_allocation
                        WHERE store_id=? AND wallet_account_id=? AND recharge_id=?
                        """,store,wallet.id(),recharge),"source_balance");
                if (sourceBalance.compareTo(bonus.subtract(beforeRecall))!=0
                        || beforeRecall.compareTo(cumulativeRecall(paid,bonus,earlier,ZERO))!=0) throw RefundSummaries.missingSource();
                rec=cumulativeRecall(paid,bonus,cumulative,beforeRecall);
                if (rec.signum()<0||rec.compareTo(sourceBalance)>0||rec.compareTo(wallet.bonus())>0)
                    throw RefundSummaries.missingSource();
                if (cumulative.compareTo(paid)==0) recalledCoupons=availableToReclaim(wallet,coupons,db.now());
            }
            before.putAll(map("recharge_id",recharge,"wallet",wallet.amounts(),
                          "previously_returned_principal",earlier.toPlainString(),
                          "previously_recalled_bonus",amount(sums,"recalled").toPlainString()));
            requireOne(db.write("""
                    INSERT INTO wallet_recharge_refund(store_id,wallet_account_id,recharge_id,returned_principal,
                      recalled_bonus,refund_mode,refund_reason,occurred_at,created_at,staff_id)
                    VALUES(?,?,?,?,?,?,?,?,?,?)
                    """,store,wallet.id(),recharge,returned,rec,mode,reason,utc(actual),utc(recorded),actor.staff()));
            String fact=db.lastId();
            posting.post(wallet,"recharge_refund",fact,returned.negate(),rec.negate(),
                    rec.signum()==0?Map.of():Map.of(recharge,rec.negate()),actual,recorded);
            for (String coupon:recalledCoupons) requireOne(db.write("""
                    UPDATE coupon_instance SET removed_at=?,row_version=row_version+1 WHERE store_id=?
                      AND customer_id=? AND source_wallet_id=? AND source_recharge_id=? AND coupon_instance_id=?
                      AND removed_at IS NULL
                    """,utc(recorded),store,customer,wallet.id(),recharge,coupon));
            return map("recharge_refund_id",fact,"recharge_id",recharge,"returned_principal",returned.toPlainString(),
                    "refund_mode",mode,"occurred_at",actual.toString(),"wallet",views.staff(actor,customer),
                    "recalled_bonus",rec.toPlainString(),"recalled_coupon_ids",recalledCoupons);
        },result->{
            String fact=(String)result.get("recharge_refund_id");
            requireOne(db.write("""
                    INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,
                      next_attempt_at,created_at) VALUES(?,?,?,?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
                    """,store,EVENT+":"+fact,EVENT,fact,db.encode(map("recharge_refund_id",fact,"recharge_id",recharge))));
        });
        return response(receipt);
    }

    private static Map<String,Object> response(Map<String,Object> receipt) {
        return map("recharge_refund_id",receipt.get("recharge_refund_id"),"recharge_id",receipt.get("recharge_id"),
                "returned_principal",receipt.get("returned_principal"),"refund_mode",receipt.get("refund_mode"),
                "occurred_at",receipt.get("occurred_at"),"wallet",receipt.get("wallet"));
    }

    static BigDecimal cumulativeRecall(BigDecimal paid,BigDecimal originalBonus,
                                       BigDecimal cumulativeReturned,BigDecimal earlierRecall) {
        return originalBonus.multiply(cumulativeReturned).divide(paid,2,RoundingMode.HALF_UP).subtract(earlierRecall);
    }

    private record Coupon(String id,Instant validUntil,boolean removed,boolean used) {}

    private List<Coupon> lockOriginalCoupons(RefundWalletPosting.Wallet wallet,String recharge) {
        var ids=db.rows("""
                SELECT CAST(coupon_instance_id AS CHAR) id FROM coupon_instance
                WHERE store_id=? AND customer_id=? AND source_wallet_id=? AND source_recharge_id=?
                  AND coupon_source_type='recharge_gift' ORDER BY coupon_instance_id
                """,wallet.store(),wallet.customer(),wallet.id(),recharge);
        var result=new ArrayList<Coupon>();
        for (var idRow:ids) {
            String id=(String)idRow.get("id");
            var row=db.one("""
                    SELECT valid_until,removed_at FROM coupon_instance WHERE store_id=? AND customer_id=?
                      AND source_wallet_id=? AND source_recharge_id=? AND coupon_instance_id=? FOR UPDATE
                    """,wallet.store(),wallet.customer(),wallet.id(),recharge,id);
            // Coupon redemption, removal and creation of a settlement hold all serialize via the parent.
            boolean used=!db.rows("SELECT 1 FROM coupon_redemption WHERE store_id=? AND coupon_instance_id=?",
                    wallet.store(),id).isEmpty();
            result.add(new Coupon(id,Instant.parse((String)row.get("valid_until")),row.get("removed_at")!=null,used));
        }
        return result;
    }

    private List<String> availableToReclaim(RefundWalletPosting.Wallet wallet,List<Coupon> coupons,Instant now) {
        var ids=new ArrayList<String>();
        for (var coupon:coupons) {
            if (coupon.removed() || coupon.used()) continue;
            if (!db.rows("""
                    SELECT 1 FROM coupon_settlement_lock WHERE store_id=? AND customer_id=? AND coupon_instance_id=?
                    """,wallet.store(),wallet.customer(),coupon.id()).isEmpty())
                throw new Fault(409,"STATE_CONFLICT");
            // C1 alone restores the other quote and removes its physical lock, even after expiry.
            if (coupon.validUntil().isAfter(now)) ids.add(coupon.id());
        }
        return ids;
    }
}
