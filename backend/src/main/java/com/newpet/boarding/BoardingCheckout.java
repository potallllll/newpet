package com.newpet.boarding;

import static com.newpet.boarding.BoardingSupport.*;
import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import com.newpet.order.*;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class BoardingCheckout {
    private final Data db;
    private final Writes writes;
    private final BoardingViews stays;
    private final OrderViews views;
    private final SettlementActions settlements;
    private final BoardingSupport support;
    BoardingCheckout(Data db, Writes writes, BoardingViews stays, OrderViews views,
                     SettlementActions settlements, BoardingSupport support) {
        this.db=db; this.writes=writes; this.stays=stays; this.views=views; this.settlements=settlements; this.support=support;
    }

    private static void active(Map<String,Object> order) {
        if(!"boarding".equals(order.get("order_type")) || !"open".equals(order.get("order_status")))
            throw new Fault(409,"STATE_CONFLICT");
    }

    public Map<String,Object> rate(Actor actor, String stay, JsonNode input, String key, String request) {
        fields(input,"order_amount_version","row_version","item_original_unit_price","audit_reason");
        String store=actor.store(), version=version(input,"order_amount_version"), rowVersion=version(input,"row_version");
        String reason=reason(input,"audit_reason");
        var amount=positiveMoney(input,"item_original_unit_price");
        // The inner, non-locking lookup is only an immutable locator; lock the parent before the stay or line.
        String order=db.one("""
SELECT CAST(order_id AS CHAR) id FROM consumption_order WHERE store_id=? AND order_id=(
 SELECT order_id FROM boarding_stay WHERE store_id=? AND boarding_id=?) FOR UPDATE
""",store,store,stay).get("id").toString();
        var root=settlements.lockOrder(store,order);
        var line=lockedStay(store,order,stay); var before=stays.detail(store,stay,null);
        return writes.recorded(actor,store,"boarding.rate",stay,key,withReason(input,reason),request,reason,
                "boarding_stay",before,r->stay,()->stays.detail(store,stay,null),()->{
                    SettlementActions.checkVersion(root,version); active(root);
                    if(!rowVersion.equals(line.get("row_version"))) throw new Fault(409,"VERSION_CONFLICT");
                    if(!"in_store".equals(line.get("boarding_status"))) throw new Fault(409,"STATE_CONFLICT");
                    if(amount.compareTo(new BigDecimal(before.get("item_original_unit_price").toString()))==0) return before;
                    db.write("""
UPDATE consumption_order_item SET item_original_unit_price=? WHERE store_id=? AND order_id=? AND order_item_id=?
""",amount,store,order,line.get("order_item_id"));
                    db.write("UPDATE boarding_stay SET row_version=row_version+1 WHERE store_id=? AND boarding_id=?",store,stay);
                    settlements.advance(store,order);
                    return stays.detail(store,stay,null);
                },r->{});
    }

    private record Time(String id,String version,Instant in,Instant out) {}
    private record Charge(Time time,Map<String,Object> old,BigDecimal rate,int nights,BigDecimal base,boolean changed) {}
    private List<Time> times(JsonNode body) {
        var times=new TreeMap<String,Time>(ID_ORDER);
        for(var n:items(body.get("items"),1,20)) {
            fields(n,"boarding_id","row_version","check_in_at","actual_checkout_at");
            var t=new Time(version(n,"boarding_id"),version(n,"row_version"),instant(text(n,"check_in_at",64)),
                    instant(text(n,"actual_checkout_at",64)));
            if(times.put(t.id(),t)!=null) throw Fault.bad();
        }
        return List.copyOf(times.values());
    }

    private Map<String,Object> lockedStay(String store,String order,String stay) {
        var row=db.one("""
SELECT CAST(boarding_id AS CHAR) boarding_id,CAST(order_item_id AS CHAR) order_item_id,CAST(customer_id AS CHAR) customer_id,
 CAST(row_version AS CHAR) row_version,boarding_status,check_in_at,expected_checkout_at,actual_checkout_at,
 boarding_checkout_confirmed_at,boarding_billable_nights FROM boarding_stay
WHERE store_id=? AND order_id=? AND boarding_id=? FOR UPDATE
""",store,order,stay);
        row.putAll(db.one("""
SELECT CAST(item_original_unit_price AS CHAR) rate,CAST(item_original_amount AS CHAR) base_amount FROM consumption_order_item
WHERE store_id=? AND order_id=? AND order_item_id=? FOR UPDATE
""",store,order,row.get("order_item_id")));
        return row;
    }

    public Map<String,Object> checkout(Actor actor,String order,String settlement,JsonNode input,String key,String request) {
        boolean correct=settlement!=null;
        if(correct) fields(input,"items","order_amount_version","audit_reason"); else fields(input,"items","order_amount_version");
        String store=actor.store(), version=version(input,"order_amount_version"), reason=reason(input,"audit_reason");
        List<Time> times=times(input);
        var root=settlements.lockOrder(store,order);
        if(correct) settlements.lockSettlement(store,order,settlement);
        var before=correct ? views.staffSettlement(store,order,settlement) : null;
        return writes.recorded(actor,store,correct?"boarding.checkout_times":"boarding.checkout",
                correct?settlement:order,key,correct?withReason(input,reason):input,request,reason,
                "order_settlement",before,r->r.get("settlement_id").toString(),
                correct ? ()->views.staffSettlement(store,order,settlement) : null,()->{
                    SettlementActions.checkVersion(root,version); active(root);
                    if(correct) {
                        if(!"boarding_batch".equals(before.get("settlement_scope")) || !"pending".equals(before.get("settlement_status"))
                                || !db.rows("SELECT payment_record_id FROM payment_record WHERE store_id=? AND settlement_id=? FOR UPDATE",
                                            store,settlement).isEmpty()) throw new Fault(409,"STATE_CONFLICT");
                        settlements.checkNoCouponLock(store,settlement);
                    }
                    Instant now=db.now();
                    var charges=new ArrayList<Charge>();
                    BigDecimal selected=BigDecimal.ZERO.setScale(2);
                    for(var t:times) {
                        var row=lockedStay(store,order,t.id());
                        BigDecimal rate=new BigDecimal(row.get("rate").toString());
                        if(correct) {
                            // Never move an item across batches: "not in this original batch" is an opaque 404.
                            rate=(BigDecimal)db.one("""
SELECT rate_snapshot FROM boarding_settlement_item WHERE store_id=? AND order_id=? AND settlement_id=? AND boarding_id=? FOR UPDATE
""",store,order,settlement,t.id()).get("rate_snapshot");
                        }
                        if(!t.version().equals(row.get("row_version"))) throw new Fault(409,"VERSION_CONFLICT");
                        if(!(correct?"checked_out":"in_store").equals(row.get("boarding_status"))) throw new Fault(409,"STATE_CONFLICT");
                        if(t.out().isAfter(now) || t.out().isBefore(t.in()) ||
                                !t.in().isBefore(instant(row.get("expected_checkout_at").toString())))
                            throw new Fault(422,"CHECKOUT_TIME_INVALID");
                        int nights=nights(t.in(),t.out());
                        var base=checkedAmount(rate.multiply(BigDecimal.valueOf(nights)));
                        boolean changed=!correct || !t.in().equals(instant(row.get("check_in_at").toString())) ||
                                !t.out().equals(instant(row.get("actual_checkout_at").toString()));
                        charges.add(new Charge(t,row,rate,nights,base,changed)); selected=selected.add(base);
                    }
                    if(correct && charges.stream().noneMatch(Charge::changed)) return before;
                    String batch=settlement;
                    if(!correct) {
                        checkedAmount(selected);
                        db.write("""
INSERT INTO order_settlement(store_id,order_id,settlement_scope,settlement_status,original_receivable_amount,final_receivable_amount,created_at)
VALUES(?,?,'boarding_batch','pending',?,?,UTC_TIMESTAMP(3))
""",store,order,selected,selected);
                        batch=db.lastId();
                    }
                    var previous=new ArrayList<Map<String,Object>>();
                    var current=new ArrayList<Map<String,Object>>();
                    for(var c:charges) {
                        if(!c.changed()) continue;
                        var t=c.time(); Object line=c.old().get("order_item_id");
                        // The first confirmation is a fact; corrections never replace it, even when a corrected
                        // actual time is later than that first confirmation.
                        db.write("""
UPDATE boarding_stay SET boarding_status='checked_out',check_in_at=?,actual_checkout_at=?,boarding_billable_nights=?,
 boarding_checkout_confirmed_at=COALESCE(boarding_checkout_confirmed_at,?),row_version=row_version+1
WHERE store_id=? AND order_id=? AND boarding_id=?
""",utc(t.in()),utc(t.out()),c.nights(),utc(now),store,order,t.id());
                        db.write("UPDATE consumption_order_item SET item_original_amount=?,confirmed_quantity=? WHERE store_id=? AND order_id=? AND order_item_id=?",
                                c.base(),c.nights(),store,order,line);
                        if(correct) db.write("""
UPDATE boarding_settlement_item SET nights_snapshot=? WHERE store_id=? AND order_id=? AND settlement_id=? AND boarding_id=?
""",c.nights(),store,order,batch,t.id());
                        else {
                            db.write("""
INSERT INTO boarding_settlement_item(store_id,order_id,settlement_id,boarding_id,order_item_id,rate_snapshot,nights_snapshot)
VALUES(?,?,?,?,?,?,?)
""",store,order,batch,t.id(),line,c.rate(),c.nights());
                            support.event(store,"boarding.checked_out",t.id(),batch,map("boarding_id",t.id(),"customer_id",c.old().get("customer_id")));
                        }
                        previous.add(c.old());
                        current.add(lockedStay(store,order,t.id()));
                    }
                    if(correct) {
                        // Recompute every line in the original batch, including unaffected pets.
                        var base=(BigDecimal)db.one("""
SELECT SUM(base_amount) total FROM boarding_settlement_item WHERE store_id=? AND order_id=? AND settlement_id=?
""",store,order,batch).get("total");
                        var delta=new BigDecimal(before.get("manual_adjustment_amount").toString());
                        BigDecimal adjusted=base.add(delta);
                        if(adjusted.signum()<0) throw new Fault(409,"STATE_CONFLICT");
                        checkedAmount(base); checkedAmount(adjusted);
                        db.write("""
UPDATE order_settlement SET original_receivable_amount=?,final_receivable_amount=? WHERE store_id=? AND order_id=? AND settlement_id=?
""",base,adjusted,store,order,batch);
                    }
                    // Public Settle­ment snapshots omit per-pet timestamps. Preserve the before/after facts privately.
                    db.write("""
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,related_request_id,audit_reason,audit_created_at)
VALUES(?,?,?,'boarding.batch_times.snapshot','order_settlement',?,?,?,?,?,UTC_TIMESTAMP(3))
""",store,"merchant_owner".equals(actor.role())?"owner":"staff",actor.staff(),batch,db.encode(previous),db.encode(current),request,reason);
                    settlements.advance(store,order);
                    return views.staffSettlement(store,order,batch);
                },r->{});
    }
}
