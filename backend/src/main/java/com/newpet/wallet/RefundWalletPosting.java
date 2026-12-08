package com.newpet.wallet;

import static com.newpet.core.Data.*;

import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.Map;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** Transaction-local refund wallet primitive. No provider or other account is called. */
@Component
@Transactional(propagation = Propagation.MANDATORY)
public class RefundWalletPosting {
    public static final BigDecimal ZERO = new BigDecimal("0.00");
    private static final BigDecimal MAX = new BigDecimal("99999999999999999.99");
    private final Data db;

    RefundWalletPosting(Data db) { this.db = db; }

    public record Wallet(String store, String customer, String id, String version,
                         BigDecimal principal, BigDecimal bonus) {
        public Map<String,Object> amounts() {
            return map("principal_balance",principal.toPlainString(),"bonus_balance",bonus.toPlainString(),
                       "row_version",version);
        }
    }

    public void lockCustomer(String store, String customer) {
        db.one("SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=? FOR UPDATE",
               store,customer);
    }

    public Wallet lockWallet(String store, String customer) {
        var row = db.one("""
                SELECT CAST(wallet_account_id AS CHAR) id,CAST(row_version AS CHAR) version,
                  principal_balance,bonus_balance FROM wallet_account
                WHERE store_id=? AND customer_id=? FOR UPDATE
                """,store,customer);
        return new Wallet(store,customer,(String)row.get("id"),(String)row.get("version"),
                          (BigDecimal)row.get("principal_balance"),(BigDecimal)row.get("bonus_balance"));
    }

    public void checkBonus(Wallet wallet) {
        var check = db.one("""
                SELECT COALESCE(SUM(balance),0) amount,
                    COALESCE(SUM(balance<0 OR balance>recharge_bonus_amount),0) improper
                FROM (SELECT r.recharge_id,r.recharge_bonus_amount,COALESCE(SUM(a.delta_amount),0) balance
                  FROM wallet_recharge r LEFT JOIN wallet_bonus_allocation a
                    ON a.store_id=r.store_id AND a.wallet_account_id=r.wallet_account_id AND a.recharge_id=r.recharge_id
                  WHERE r.store_id=? AND r.wallet_account_id=? GROUP BY r.recharge_id,r.recharge_bonus_amount) r
                """,wallet.store(),wallet.id());
        if (((Number)check.get("improper")).intValue()!=0
                || ((BigDecimal)check.get("amount")).compareTo(wallet.bonus())!=0) throw Fault.unavailable();
    }

    public void post(Wallet wallet, String event, String fact, BigDecimal principal, BigDecimal bonus,
                     Map<String,BigDecimal> allocations, Instant occurred, Instant recorded) {
        var afterP = wallet.principal().add(principal);
        var afterB = wallet.bonus().add(bonus);
        BigDecimal sourceTotal = allocations.values().stream().reduce(ZERO,BigDecimal::add);
        if (sourceTotal.compareTo(bonus)!=0 || allocations.values().stream().anyMatch(x->x.signum()!=bonus.signum()))
            throw Fault.unavailable();
        if (afterP.signum()<0 || afterB.signum()<0 || afterP.add(afterB).compareTo(MAX)>0)
            throw new Fault(422,"BUSINESS_RULE_VIOLATION");
        requireOne(db.write("""
                UPDATE wallet_account SET principal_balance=?,bonus_balance=?,row_version=row_version+1
                WHERE store_id=? AND customer_id=? AND wallet_account_id=? AND row_version=?
                """,afterP,afterB,wallet.store(),wallet.customer(),wallet.id(),wallet.version()));
        requireOne(db.write("""
                INSERT INTO wallet_ledger(store_id,wallet_account_id,event_kind,fact_id,
                  principal_before,bonus_before,principal_delta,bonus_delta,occurred_at,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?)
                """,wallet.store(),wallet.id(),event,fact,wallet.principal(),wallet.bonus(),principal,bonus,
                   utc(occurred),utc(recorded)));
        String ledger = db.lastId();
        allocations.forEach((id,delta)-> requireOne(db.write("""
                INSERT INTO wallet_bonus_allocation(store_id,wallet_account_id,recharge_id,balance_ledger_id,delta_amount)
                VALUES(?,?,?,?,?)
                """,wallet.store(),wallet.id(),id,ledger,delta)));
        checkBonus(new Wallet(wallet.store(),wallet.customer(),wallet.id(),wallet.version(),afterP,afterB));
    }

    public static void requireOne(int count) {
        if (count!=1) throw Fault.unavailable();
    }
}
