package com.newpet.order;

import static com.newpet.core.Data.*;
import static com.newpet.wallet.RefundWalletPosting.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import com.newpet.wallet.RefundWalletPosting;
import com.newpet.order.RefundPaymentFacts.Split;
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
    private final RefundPaymentFacts facts;

    ConsumptionRefunds(Data db, Writes writes, SettlementActions orders, OrderViews views,
                       RefundDrafts drafts, RefundSummaries summaries, RefundWalletPosting wallets, RefundPaymentFacts facts) {
        this.facts=facts;
        this.db=db; this.writes=writes; this.orders=orders; this.views=views;
        this.drafts=drafts; this.summaries=summaries; this.wallets=wallets;
    }

    private static Fault conflict() { return new Fault(409,"STATE_CONFLICT"); }
    private static Fault limit() { return new Fault(422,"REFUND_LIMIT_EXCEEDED"); }

    public Map<String,Object> confirm(Actor actor,String order,String settlement,String draft,
                                      JsonNode input,String key,String request,boolean enabled) {
        fields(input,"order_amount_version","refund_request_version","refund_reason","refunded_at");
        Writes.validateKey(key);
        String version=version(input,"order_amount_version"), draftVersion=version(input,"refund_request_version");
        String reason=requiredReason(input,"refund_reason");
        String timestamp=text(input,"refunded_at",64);
        if (!timestamp.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})"))
            throw Fault.bad();
        Instant actual=instant(timestamp);
        if (utc(actual).getYear()<1000||utc(actual).getYear()>9999) throw Fault.bad();
        com.fasterxml.jackson.databind.node.ObjectNode normalized = input.deepCopy();
        normalized.put("refund_reason",reason).put("refunded_at",actual.toString());
        var canonical = Writes.CanonicalRequest.withReason(normalized, input, "refund_reason").canonicalOnly();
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
            var sources=facts.inspect(store,order,settlement,true,new BigDecimal((String)before.get("final_receivable_amount")));
            sources.checkCapacity(amounts.amounts());
            var plan=allocate(sources.splits(),amounts.amounts(),actual);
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
                var bonusBySplit=new LinkedHashMap<String,BigDecimal>();
                for (var leg:plan) if ("wallet".equals(leg.method())) bonusBySplit.put(leg.split(),leg.bonus());
                gifts=sources.giftsFor(bonusBySplit);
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

    private record Leg(String split,String method,BigDecimal amount,BigDecimal principal,BigDecimal bonus) {}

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

}
