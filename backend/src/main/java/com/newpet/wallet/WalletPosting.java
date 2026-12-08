package com.newpet.wallet;

import static com.newpet.core.Data.utc;

import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** Wallet leg of a first settlement. The settlement caller owns the encompassing transaction. */
@Component
@Transactional(propagation = Propagation.MANDATORY)
public class WalletPosting {
    private final Data db;

    WalletPosting(Data db) {
        this.db = db;
    }

    private record GiftDebit(String recharge, BigDecimal amount) {}

    /** A transaction-local plan tied to the locked wallet and its exact original balance version. */
    public static final class Prepared {
        private final String store, customer, wallet, version;
        private final BigDecimal principalBefore, bonusBefore, principal, bonus;
        private final List<GiftDebit> gifts;

        private Prepared(String store, String customer, String wallet, String version,
                         BigDecimal principalBefore, BigDecimal bonusBefore, BigDecimal principal,
                         BigDecimal bonus, List<GiftDebit> gifts) {
            this.store = store;
            this.customer = customer;
            this.wallet = wallet;
            this.version = version;
            this.principalBefore = principalBefore;
            this.bonusBefore = bonusBefore;
            this.principal = principal;
            this.bonus = bonus;
            this.gifts = List.copyOf(gifts);
        }
    }

    public Prepared prepare(String store, Object customer, BigDecimal amount) {
        if (customer == null) throw insufficient();
        if (amount.signum() <= 0 || amount.stripTrailingZeros().scale() > 2) throw Fault.bad();
        // Match recharge's direct customer -> wallet X-lock order, including no-wallet customers.
        db.one("""
SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=? FOR UPDATE
""", store, customer);
        var wallets = db.rows("""
SELECT CAST(wallet_account_id AS CHAR) wallet_id,CAST(row_version AS CHAR) version,
  principal_balance,bonus_balance FROM wallet_account WHERE store_id=? AND customer_id=? FOR UPDATE
""", store, customer);
        if (wallets.isEmpty()) throw insufficient();
        var row = wallets.getFirst();
        var principalBefore = (BigDecimal) row.get("principal_balance");
        var bonusBefore = (BigDecimal) row.get("bonus_balance");
        var principal = principalBefore.min(amount);
        var bonus = amount.subtract(principal);
        if (bonus.compareTo(bonusBefore) > 0) throw insufficient();

        String wallet = (String) row.get("wallet_id");
        var gifts = bonus.signum() == 0 ? List.<GiftDebit>of() : planGifts(store, wallet, bonusBefore, bonus);
        return new Prepared(store, customer.toString(), wallet, (String) row.get("version"),
                principalBefore, bonusBefore, principal, bonus, gifts);
    }

    private List<GiftDebit> planGifts(String store, String wallet, BigDecimal balance, BigDecimal debit) {
        // A locking wallet read serializes all recharge/consumption/refund postings for this wallet.
        // Historical allocation edges are immutable; compute from their deltas, never from a
        // template, a current global balance alone, or the original external occurred_at.
        var sources = db.rows("""
SELECT CAST(r.recharge_id AS CHAR) recharge_id,r.recharge_bonus_amount,
  COALESCE(SUM(a.delta_amount),0) available
FROM wallet_recharge r
LEFT JOIN wallet_bonus_allocation a ON a.store_id=r.store_id AND a.wallet_account_id=r.wallet_account_id
  AND a.recharge_id=r.recharge_id
WHERE r.store_id=? AND r.wallet_account_id=?
GROUP BY r.created_at,r.recharge_id,r.recharge_bonus_amount
HAVING available<>0
ORDER BY r.created_at,r.recharge_id
""", store, wallet);
        var plan = new ArrayList<GiftDebit>();
        var total = BigDecimal.ZERO;
        var remaining = debit;
        for (var source : sources) {
            var available = (BigDecimal) source.get("available");
            if (available.signum() < 0 || available.compareTo((BigDecimal) source.get("recharge_bonus_amount")) > 0)
                throw Fault.unavailable();
            total = total.add(available);
            if (remaining.signum() > 0) {
                var used = available.min(remaining);
                plan.add(new GiftDebit((String) source.get("recharge_id"), used));
                remaining = remaining.subtract(used);
            }
        }
        // Do not invent a source or debit an unreconciled balance.
        if (remaining.signum() != 0 || total.compareTo(balance) != 0) throw Fault.unavailable();
        return plan;
    }

    public void post(Prepared prepared, String store, Object customer, String order, String settlement,
                     String payment, int slot, Instant recordedAt) {
        if (prepared == null || customer == null || !prepared.store.equals(store)
                || !prepared.customer.equals(customer.toString()) || (slot != 1 && slot != 2))
            throw Fault.unavailable();
        var p = prepared;
        var at = utc(recordedAt);
        var total = p.principal.add(p.bonus);
        requireOne(db.write("""
INSERT INTO payment_split(store_id,settlement_id,payment_record_id,customer_id,split_slot,payment_method,
    payment_amount,wallet_account_id,wallet_principal_part,wallet_bonus_part)
SELECT store_id,settlement_id,payment_record_id,customer_id,?,'wallet',?,?,?,?
FROM payment_record
WHERE store_id=? AND order_id=? AND settlement_id=? AND payment_record_id=? AND customer_id=?
  AND record_kind='initial_settlement' AND payment_confirmed_at=? AND total_payment_amount>=?
""", slot, total, p.wallet, p.principal, p.bonus, store, order, settlement, payment, customer, at, total));
        requireOne(db.write("""
UPDATE wallet_account SET principal_balance=?,bonus_balance=?,row_version=row_version+1
WHERE store_id=? AND wallet_account_id=? AND customer_id=? AND row_version=?
  AND principal_balance=? AND bonus_balance=?
""", p.principalBefore.subtract(p.principal), p.bonusBefore.subtract(p.bonus),
                store, p.wallet, customer, p.version, p.principalBefore, p.bonusBefore));
        requireOne(db.write("""
INSERT INTO wallet_ledger(store_id,wallet_account_id,event_kind,fact_id,principal_before,bonus_before,
    principal_delta,bonus_delta,occurred_at,created_at) VALUES(?,?,'consumption',?,?,?,?,?,?,?)
""", store, p.wallet, payment, p.principalBefore, p.bonusBefore, p.principal.negate(), p.bonus.negate(), at, at));
        String ledger = db.lastId();
        for (var gift : p.gifts) requireOne(db.write("""
INSERT INTO wallet_bonus_allocation(store_id,wallet_account_id,recharge_id,balance_ledger_id,delta_amount)
VALUES(?,?,?,?,?)
""", store, p.wallet, gift.recharge(), ledger, gift.amount().negate()));
    }

    private static Fault insufficient() {
        return new Fault(422, "INSUFFICIENT_BALANCE");
    }

    private static void requireOne(int written) {
        if (written != 1) throw Fault.unavailable();
    }
}
