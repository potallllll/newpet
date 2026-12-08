package com.newpet.order;

import static com.newpet.core.Data.*;
import static com.newpet.wallet.RefundWalletPosting.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import com.newpet.wallet.RefundWalletPosting;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** Confirm a staff-entered refund against immutable original-channel and wallet-source facts. */
@Component
@Transactional(propagation = Propagation.MANDATORY)
public class ConsumptionRefunds {
    private static final String EVENT = "refund.consumption_confirmed";
    private final Data db;
    private final Writes writes;
    private final SettlementActions orders;
    private final OrderViews views;
    private final RefundDrafts drafts;
    private final RefundSummaries summaries;
    private final RefundWalletPosting wallets;

    ConsumptionRefunds(Data db, Writes writes, SettlementActions orders, OrderViews views,
                       RefundDrafts drafts, RefundSummaries summaries, RefundWalletPosting wallets) {
        this.db=db; this.writes=writes; this.orders=orders; this.views=views;
        this.drafts=drafts; this.summaries=summaries; this.wallets=wallets;
    }

    private static Fault conflict() { return new Fault(409,"STATE_CONFLICT"); }
    private static Fault limit() { return new Fault(422,"REFUND_LIMIT_EXCEEDED"); }
    private static BigDecimal money(Map<String,Object> row, String key) { return (BigDecimal)row.get(key); }
    private static String value(Map<String,Object> row, String key) { return (String)row.get(key); }

    public Map<String,Object> confirm(Actor actor,String order,String settlement,String draft,
                                      JsonNode input,String key,String request,boolean enabled) {
        fields(input,"order_amount_version","refund_request_version","refund_reason","refunded_at");
        Writes.validateKey(key);
        String version=version(input,"order_amount_version"), draftVersion=version(input,"refund_request_version");
        String reason=text(input,"refund_reason",255).strip();
        String timestamp=text(input,"refunded_at",64);
        if (!timestamp.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})"))
            throw Fault.bad();
        Instant actual=instant(timestamp);
        if (utc(actual).getYear()<1000||utc(actual).getYear()>9999) throw Fault.bad();
        var canonical=(com.fasterxml.jackson.databind.node.ObjectNode)input.deepCopy();
        canonical.put("refund_reason",reason).put("refunded_at",actual.toString());
        String store=actor.store();
        if (!enabled) {
            drafts.scope(actor,order,settlement,draft);
            return response(writes.readOnlyDerivedStaffReplay(actor,store,EVENT,draft,key,canonical,"refund_record",
                    (fact,result)->draft.equals(result.get("refund_request_id")) && fact.equals(result.get("refund_record_id"))
                        && !db.rows("""
                            SELECT 1 FROM refund_record WHERE store_id=? AND order_id=? AND settlement_id=?
                              AND refund_record_id=? AND refund_recorded_by_staff_id=?
                            """,store,order,settlement,fact,actor.staff()).isEmpty()).orElseThrow(Fault::unavailable));
        }
        var root=orders.lockOrder(store,order);
        orders.lockSettlement(store,order,settlement);
        var row=db.one("""
                SELECT CAST(refund_request_version AS CHAR) version,request_state,request_payload FROM refund_request
                WHERE store_id=? AND order_id=? AND settlement_id=? AND refund_request_id=? FOR UPDATE
                """,store,order,settlement,draft);
        var before=views.staffSettlement(store,order,settlement);
        var auditBefore=map("settlement",before,"refund_request_id",draft,"refund_request_version",row.get("version"));
        var receipt=writes.recorded(actor,store,EVENT,draft,key,canonical,request,reason,"refund_record",auditBefore,
                result->(String)result.get("refund_record_id"),()->{
            SettlementActions.checkVersion(root,version);
            if (!draftVersion.equals(row.get("version"))) throw new Fault(409,"VERSION_CONFLICT");
            if (!"editing".equals(row.get("request_state")) || !"paid".equals(before.get("settlement_status"))) throw conflict();
            Instant recorded=db.now();
            if (actual.isAfter(recorded) || utc(actual).getYear()<1000) throw Fault.bad();
            var amounts=drafts.parse(db.decode(row.get("request_payload")));
            drafts.checkCapacity(actor,order,settlement,amounts);
            var splits=sourceSplits(store,order,settlement);
            var plan=allocate(splits,amounts.amounts(),actual);
            BigDecimal principal=plan.stream().map(Leg::principal).reduce(ZERO,BigDecimal::add),
                       bonus=plan.stream().map(Leg::bonus).reduce(ZERO,BigDecimal::add);
            RefundWalletPosting.Wallet wallet=null;
            Map<String,BigDecimal> gifts=Map.of();
            if (principal.add(bonus).signum()>0) {
                Object originalCustomer=root.get("customer_id");
                if (originalCustomer==null) throw RefundSummaries.missingSource();
                wallets.lockCustomer(store,originalCustomer.toString());
                wallet=wallets.lockWallet(store,originalCustomer.toString());
                summaries.verifyWalletEvidence(store,wallet.id(),wallet.principal(),wallet.bonus());
                gifts=walletSources(wallet,settlement,splits,plan);
                auditBefore.put("wallet",wallet.amounts());
            }
            requireOne(db.write("""
                    INSERT INTO refund_record(store_id,order_id,settlement_id,refund_requested_amount,refund_reason,
                        refunded_at,refund_recorded_at,refund_recorded_by_staff_id) VALUES(?,?,?,?,?,?,?,?)
                    """,store,order,settlement,amounts.total(),reason,utc(actual),utc(recorded),actor.staff()));
            String refund=db.lastId();
            for (var leg:plan) requireOne(db.write("""
                    INSERT INTO refund_allocation(store_id,settlement_id,refund_record_id,payment_split_id,refund_method,
                       refund_method_amount,principal_refund,bonus_refund) VALUES(?,?,?,?,?,?,?,?)
                    """,store,settlement,refund,leg.split(),leg.method(),leg.amount(),leg.principal(),leg.bonus()));
            if (wallet!=null) wallets.post(wallet,"consumption_refund",refund,principal,bonus,gifts,actual,recorded);
            requireOne(db.write("""
                    UPDATE refund_request SET request_state='confirmed',refund_request_version=refund_request_version+1,
                      editing_staff_id=?,editing_platform_id=NULL
                    WHERE store_id=? AND order_id=? AND settlement_id=? AND refund_request_id=? AND request_state='editing'
                    """,actor.staff(),store,order,settlement,draft));
            orders.advance(store,order);
            return map("refund_record_id",refund,"refund_requested_amount",amounts.total().toPlainString(),
                       "settlement",views.staffSettlement(store,order,settlement),"refund_request_id",draft,
                       "refund_request_state","confirmed","refunded_at",actual.toString(),
                       "wallet",wallet==null?null:map("principal_balance",wallet.principal().add(principal).toPlainString(),
                            "bonus_balance",wallet.bonus().add(bonus).toPlainString(),
                            "row_version",new java.math.BigInteger(wallet.version()).add(java.math.BigInteger.ONE).toString()));
        },result->{
            String refund=(String)result.get("refund_record_id");
            requireOne(db.write("""
                    INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,
                      next_attempt_at,created_at) VALUES(?,?,?,?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
                    """,store,EVENT+":"+refund,EVENT,refund,
                    db.encode(map("refund_record_id",refund,"order_id",order,"settlement_id",settlement))));
        });
        return response(receipt);
    }

    private static Map<String,Object> response(Map<String,Object> receipt) {
        return map("refund_record_id",receipt.get("refund_record_id"),
                   "refund_requested_amount",receipt.get("refund_requested_amount"),
                   "settlement",receipt.get("settlement"));
    }

    private record Split(String id,String payment,String method,String wallet,Instant occurred,
                         BigDecimal gross,BigDecimal principal,BigDecimal bonus,
                         BigDecimal remaining,BigDecimal principalLeft,BigDecimal bonusLeft) {}
    private record Leg(String split,String method,BigDecimal amount,BigDecimal principal,BigDecimal bonus) {}

    private List<Split> sourceSplits(String store,String order,String settlement) {
        var rows=db.rows("""
                SELECT CAST(s.payment_split_id AS CHAR) id,CAST(s.payment_record_id AS CHAR) payment,
                  s.payment_method method,CAST(s.wallet_account_id AS CHAR) wallet,s.payment_amount gross,
                  s.wallet_principal_part principal,s.wallet_bonus_part bonus,
                  IF(s.payment_method='wallet',p.payment_confirmed_at,COALESCE(e.occurred_at,p.payment_occurred_at)) occurred,
                  s.payment_amount-COALESCE(a.returned,0) remaining,
                  s.wallet_principal_part-COALESCE(a.principal,0) principal_left,
                  s.wallet_bonus_part-COALESCE(a.bonus,0) bonus_left
                FROM payment_record p JOIN payment_split s ON s.store_id=p.store_id AND s.settlement_id=p.settlement_id
                  AND s.payment_record_id=p.payment_record_id AND s.customer_scope_id=p.customer_scope_id
                LEFT JOIN external_collection_evidence e ON e.store_id=s.store_id
                  AND e.external_collection_id=s.external_collection_id AND e.payment_method=s.payment_method
                LEFT JOIN LATERAL (SELECT SUM(refund_method_amount) returned,SUM(principal_refund) principal,
                    SUM(bonus_refund) bonus FROM refund_allocation a WHERE a.store_id=s.store_id
                    AND a.settlement_id=s.settlement_id AND a.payment_split_id=s.payment_split_id) a ON TRUE
                WHERE p.store_id=? AND p.order_id=? AND p.settlement_id=?
                ORDER BY p.payment_record_id,s.payment_split_id
                """,store,order,settlement);
        var sources=new ArrayList<Split>();
        for (var r:rows) {
            var s=new Split(value(r,"id"),value(r,"payment"),value(r,"method"),value(r,"wallet"),
                    Instant.parse(value(r,"occurred")),money(r,"gross"),money(r,"principal"),money(r,"bonus"),
                    money(r,"remaining"),money(r,"principal_left"),money(r,"bonus_left"));
            if (s.remaining().signum()<0 || s.principalLeft().signum()<0 || s.bonusLeft().signum()<0
                    || ("wallet".equals(s.method()) && s.principalLeft().add(s.bonusLeft()).compareTo(s.remaining())!=0))
                throw RefundSummaries.missingSource();
            sources.add(s);
        }
        return sources;
    }

    /** Original channel is manual, but source rows are deterministic. Across wallet splits use
     * all remaining original principal before any original bonus, not a split-by-split ratio. */
    private List<Leg> allocate(List<Split> splits,Map<String,BigDecimal> amounts,Instant actual) {
        var plan=new ArrayList<Leg>();
        for (var ask:amounts.entrySet()) {
            String method=ask.getKey();
            BigDecimal left=ask.getValue();
            var originals=splits.stream().filter(s->s.method().equals(method)).toList();
            if ("wallet".equals(method)) {
                var principals=new HashMap<String,BigDecimal>();
                for (Split s:originals) {
                    BigDecimal p=s.principalLeft().min(left);
                    principals.put(s.id(),p);
                    left=left.subtract(p);
                }
                for (Split s:originals) {
                    BigDecimal p=principals.get(s.id()), b=s.bonusLeft().min(left);
                    left=left.subtract(b);
                    if (p.add(b).signum()>0) {
                        if (actual.isBefore(s.occurred())) throw Fault.bad();
                        plan.add(new Leg(s.id(),method,p.add(b),p,b));
                    }
                }
            } else {
                for (Split s:originals) {
                    BigDecimal take=s.remaining().min(left);
                    if (take.signum()>0) {
                        if (actual.isBefore(s.occurred())) throw Fault.bad();
                        plan.add(new Leg(s.id(),method,take,ZERO,ZERO));
                        left=left.subtract(take);
                    }
                }
            }
            if (left.signum()!=0) throw limit();
        }
        return plan;
    }

    private Map<String,BigDecimal> walletSources(RefundWalletPosting.Wallet wallet,String settlement,
                                                 List<Split> splits,List<Leg> plan) {
        var remaining=new HashMap<String,LinkedHashMap<String,BigDecimal>>();
        for (Split s:splits) {
            if (!"wallet".equals(s.method())) continue;
            if (!wallet.id().equals(s.wallet())) throw RefundSummaries.missingSource();
            var ledger=db.rows("""
                    SELECT CAST(balance_ledger_id AS CHAR) id,principal_delta,bonus_delta FROM wallet_ledger
                    WHERE store_id=? AND wallet_account_id=? AND event_kind='consumption' AND fact_id=?
                    """,wallet.store(),wallet.id(),s.payment());
            if (ledger.size()!=1 || money(ledger.getFirst(),"principal_delta").negate().compareTo(s.principal())!=0
                    || money(ledger.getFirst(),"bonus_delta").negate().compareTo(s.bonus())!=0) throw RefundSummaries.missingSource();
            var debits=sourceEdges(wallet,value(ledger.getFirst(),"id"),false);
            if (debits.values().stream().reduce(ZERO,BigDecimal::add).compareTo(s.bonus())!=0) throw RefundSummaries.missingSource();
            remaining.put(s.id(),debits);
        }

        // Replay historical source allocations from exact original payment split and verify against each
        // refund ledger, including split payments sharing more than one gift source.
        var history=db.rows("""
                SELECT CAST(f.refund_record_id AS CHAR) refund, CAST(a.payment_split_id AS CHAR) split,
                  a.principal_refund principal,a.bonus_refund bonus,
                  CAST(l.balance_ledger_id AS CHAR) ledger,l.principal_delta logged_principal,l.bonus_delta logged_bonus
                FROM refund_record f JOIN refund_allocation a ON a.store_id=f.store_id
                  AND a.settlement_id=f.settlement_id AND a.refund_record_id=f.refund_record_id
                LEFT JOIN wallet_ledger l ON l.store_id=f.store_id AND l.wallet_account_id=?
                  AND l.event_kind='consumption_refund' AND l.fact_id=f.refund_record_id
                WHERE f.store_id=? AND f.settlement_id=? AND a.refund_method='wallet'
                ORDER BY f.refund_record_id, a.payment_split_id
                """,wallet.id(),wallet.store(),settlement);
        var groups=new LinkedHashMap<String,List<Map<String,Object>>>();
        for (var r:history) groups.computeIfAbsent(value(r,"refund"),ignored->new ArrayList<>()).add(r);
        for (var prior:groups.values()) {
            var first=prior.getFirst();
            String ledger=value(first,"ledger");
            if (ledger==null) throw RefundSummaries.missingSource();
            var applied=new HashMap<String,BigDecimal>();
            BigDecimal p=ZERO, b=ZERO;
            for (var r:prior) {
                BigDecimal bonus=money(r,"bonus");
                p=p.add(money(r,"principal")); b=b.add(bonus);
                sourceTake(remaining.get(value(r,"split")),bonus,applied);
            }
            if (p.compareTo(money(first,"logged_principal"))!=0 || b.compareTo(money(first,"logged_bonus"))!=0
                    || !applied.equals(sourceEdges(wallet,ledger,true))) throw RefundSummaries.missingSource();
        }
        var result=new LinkedHashMap<String,BigDecimal>();
        for (var leg:plan) if ("wallet".equals(leg.method())) sourceTake(remaining.get(leg.split()),leg.bonus(),result);
        return result;
    }

    private LinkedHashMap<String,BigDecimal> sourceEdges(RefundWalletPosting.Wallet wallet,String ledger,boolean restoring) {
        var edges=db.rows("""
                SELECT CAST(r.recharge_id AS CHAR) id,a.delta_amount delta
                FROM wallet_bonus_allocation a JOIN wallet_recharge r ON r.store_id=a.store_id
                  AND r.wallet_account_id=a.wallet_account_id AND r.recharge_id=a.recharge_id
                WHERE a.store_id=? AND a.wallet_account_id=? AND a.balance_ledger_id=?
                ORDER BY r.created_at,r.recharge_id
                """,wallet.store(),wallet.id(),ledger);
        var amounts=new LinkedHashMap<String,BigDecimal>();
        for (var edge:edges) {
            BigDecimal delta=restoring?money(edge,"delta"):money(edge,"delta").negate();
            if (delta.signum()<=0) throw RefundSummaries.missingSource();
            amounts.put(value(edge,"id"),delta);
        }
        return amounts;
    }

    private void sourceTake(LinkedHashMap<String,BigDecimal> remaining,BigDecimal bonus,Map<String,BigDecimal> result) {
        if (remaining==null) throw RefundSummaries.missingSource();
        for (var edge:remaining.entrySet()) {
            if (bonus.signum()==0) break;
            BigDecimal take=bonus.min(edge.getValue());
            if (take.signum()>0) {
                edge.setValue(edge.getValue().subtract(take));
                result.merge(edge.getKey(),take,BigDecimal::add);
                bonus=bonus.subtract(take);
            }
        }
        if (bonus.signum()!=0) throw RefundSummaries.missingSource();
    }
}
