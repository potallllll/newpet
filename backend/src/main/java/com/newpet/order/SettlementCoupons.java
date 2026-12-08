package com.newpet.order;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Secrets;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import java.math.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public final class SettlementCoupons {
    private final Data db; private final Writes writes; private final OrderViews views;
    private final SettlementActions actions; private final Pages pages; private final Secrets secrets;
    private final Duration window;
    private static final String ISSUED="""
SELECT CAST(i.coupon_instance_id AS CHAR) coupon_instance_id,CAST(i.coupon_template_id AS CHAR) coupon_template_id,
 i.entitlement_kind,i.coupon_source_type,i.valid_from,i.valid_until,i.terms_snapshot
FROM coupon_instance i
""";
    private static final String USABLE="""
 AND i.entitlement_kind='coupon' AND i.removed_at IS NULL AND i.valid_from<=UTC_TIMESTAMP(3)
 AND i.valid_until>UTC_TIMESTAMP(3) AND NOT EXISTS
 (SELECT 1 FROM coupon_redemption r WHERE r.coupon_instance_id=i.coupon_instance_id)
""";
    SettlementCoupons(Data db,Writes writes,OrderViews views,SettlementActions actions,Pages pages,Secrets secrets,
            @Value("${newpet.coupon-foundation.quote-window:PT3M}") Duration window) {
        this.db=db;this.writes=writes;this.views=views;this.actions=actions;this.pages=pages;this.secrets=secrets;
        if(window.isNegative()||window.toMillis()<1)throw new IllegalArgumentException("positive quote window required");
        this.window=window;
    }
    private record Target(String store,String order,String settlement,Map<String,Object> root,Map<String,Object> before) {}
    private Target target(String store,String order,String settlement) {
        var root=actions.lockOrder(store,order);
        actions.lockSettlement(store,order,settlement);
        if(root.get("customer_id")==null) throw Fault.missing();
        return new Target(store,order,settlement,root,views.staffSettlement(store,order,settlement));
    }
    private void due(Target t) {
        SettlementActions.checkPending(t.root,t.before);
        actions.requireDue(t.store,t.order,t.root,t.before);
    }
    private List<SettlementCouponQuote.Line> lines(Target t) {
        if("boarding".equals(t.root.get("order_type"))) {
            return db.rows("""
SELECT base_amount FROM boarding_settlement_item
WHERE store_id=? AND order_id=? AND settlement_id=? ORDER BY order_item_id
""",t.store,t.order,t.settlement).stream()
                    .map(r->new SettlementCouponQuote.Line("boarding",null,null,(BigDecimal)r.get("base_amount"))).toList();
        }
        // Snapshots distinguish chargeable service lines (including add-on care) without current catalog prices.
        // Cancelled pet charges are excluded; any unexplained total difference makes the quote unavailable.
        return db.rows("""
SELECT CASE WHEN i.item_kind='product' THEN 'product'
            ELSE COALESCE(i.item_snapshot->>'$.business_item_category', i.item_snapshot->>'$.appointment_type') END category,
 CAST(i.service_item_id AS CHAR) service_id,CAST(i.sku_id AS CHAR) sku,i.item_original_amount
FROM consumption_order_item i
WHERE i.store_id=? AND i.order_id=? AND
 ((i.item_kind='product' AND i.confirmed_quantity>0)
 OR (i.item_kind='service' AND EXISTS (SELECT 1 FROM service_record r WHERE r.store_id=i.store_id
 AND r.order_id=i.order_id AND r.store_pet_id=i.store_pet_id AND r.service_internal_status IN ('completed','interrupted'))))
ORDER BY i.order_item_id
""",t.store,t.order).stream().map(row->new SettlementCouponQuote.Line((String)row.get("category"),
                (String)row.get("service_id"),(String)row.get("sku"),(BigDecimal)row.get("item_original_amount"))).toList();
    }
    private BigDecimal beforeSelection(Target t,Map<String,Object> old) {
        if(old==null || !t.settlement.equals(old.get("settlement_id"))) {
            return new BigDecimal(t.before.get("final_receivable_amount").toString());
        }
        return restoreAmount(t,old);
    }
    private BigDecimal original(Target t) {
        return new BigDecimal(t.before.get("original_receivable_amount").toString());
    }
    private static Fault unavailable(){return new Fault(422,"COUPON_UNAVAILABLE");}
    private boolean claimedByOtherBatch(Target t) {
        return !db.rows("""
SELECT 1 FROM coupon_redemption WHERE ordinary_order_guard=?
UNION ALL SELECT 1 FROM coupon_settlement_lock WHERE ordinary_order_guard=? AND settlement_id<>?
 AND lock_expires_at>UTC_TIMESTAMP(3) LIMIT 1
""",t.order,t.order,t.settlement).isEmpty();
    }
    public Map<String,Object> list(Actor a,String order,String settlement,String cursor,int count) {
        var t=target(a.store(),order,settlement); due(t);
        String scope="settlement-coupon:"+List.of(t.store,a.staff(),order,settlement,t.root.get("version"));
        String last=pages.after(cursor,scope);
        var result=new ArrayList<Map<String,Object>>();
        if(!claimedByOtherBatch(t)) {
            var facts=lines(t);
            var former=orderLock(t);
            BigDecimal original=original(t), prior=beforeSelection(t,former);
            // Keyset-scan in bounded chunks; do not apply page size before eligibility filtering.
            while(result.size()<=count) {
                var chunk=db.rows(ISSUED+" WHERE i.store_id=? AND i.customer_id=? AND i.coupon_instance_id>? "+USABLE+"""
 AND NOT EXISTS (SELECT 1 FROM coupon_settlement_lock l WHERE l.coupon_instance_id=i.coupon_instance_id
 AND l.lock_expires_at>UTC_TIMESTAMP(3)) ORDER BY i.coupon_instance_id LIMIT 64
""",t.store,t.root.get("customer_id"),last);
                for(var row:chunk) {
                    var snapshot=db.decode(row.remove("terms_snapshot"));
                    last=(String)row.get("coupon_instance_id");
                    if(SettlementCouponQuote.quote(snapshot,facts,original,prior)==null) continue;
                    row.put("coupon_name",snapshot.get("coupon_name").asText());row.put("terms",snapshot.get("terms"));
                    row.put("invite_code_activity_description",null);row.put("coupon_status","available");
                    result.add(row);if(result.size()>count) break;
                }
                if(chunk.size()<64) break;
            }
        }
        return pages.page(result,"coupon_instance_id",count,scope);
    }
    private Map<String,Object> orderLock(Target t) {
        return db.rows("""
SELECT CAST(coupon_instance_id AS CHAR) id,CAST(settlement_id AS CHAR) settlement_id,
 HEX(lock_token) nonce,lock_expires_at FROM coupon_settlement_lock WHERE ordinary_order_guard=?
""",t.order).stream().findFirst().orElse(null);
    }
    private void lockInstances(Target t,String... ids) {
        // Both old and requested instances use the same global numeric ordering; no shared-lock upgrades.
        var ordered=new TreeSet<String>(Comparator.comparing(BigInteger::new));
        for(String id:ids) if(id!=null) ordered.add(id);
        for(String id:ordered) db.one("SELECT coupon_instance_id FROM coupon_instance WHERE store_id=? AND customer_id=? AND coupon_instance_id=? FOR UPDATE",
                t.store,t.root.get("customer_id"),id);
    }
    private static final String LOCK_ACTION="settlement.coupon_lock";
    private String bearer(Target t,String nonce) {
        return secrets.tag("coupon-settlement-lock-v1",t.store+":"+t.order+":"+t.settlement+":"+nonce);
    }
    private JsonNode lockReceipt(Target t,Map<String,Object> old) {
        // Receipt stores nonce (not bearer token), preselection price and approved calculation.
        var receipt=db.rows("""
SELECT new_state FROM audit_log
WHERE store_id=? AND object_type='order_settlement' AND object_id=? AND action_key=?
 AND new_state->>'$.nonce'=? ORDER BY audit_log_id DESC LIMIT 1
""",t.store,t.settlement,LOCK_ACTION,old.get("nonce"));
        if(receipt.isEmpty()) throw unavailable();
        return db.decode(receipt.getFirst().get("new_state"));
    }
    private BigDecimal restoreAmount(Target t,Map<String,Object> old) {
        return receiptAmount(lockReceipt(t,old),"restore_amount");
    }
    private static BigDecimal receiptAmount(JsonNode receipt,String field) {
        var value=receipt.path(field);
        if(!value.isTextual()) throw unavailable();
        try {
            return new BigDecimal(value.asText());
        } catch(NumberFormatException invalid) {
            throw unavailable();
        }
    }
    private void delete(Target t,Map<String,Object> old) {
        if(db.write("DELETE FROM coupon_settlement_lock WHERE store_id=? AND order_id=? AND settlement_id=? AND coupon_instance_id=? AND lock_token=UNHEX(?)",
                t.store,t.order,t.settlement,old.get("id"),old.get("nonce"))!=1) throw unavailable();
    }
    public Map<String,Object> lock(Actor a,String order,String settlement,JsonNode body,String key,String rid) {
        fields(body,"coupon_instance_id","order_amount_version");
        String wanted=version(body,"coupon_instance_id"),v=version(body,"order_amount_version");
        var t=target(a.store(),order,settlement);
        var receipt=writes.recorded(a,t.store,LOCK_ACTION,settlement,key,body,rid,null,"order_settlement",t.before,x->settlement,()->{
            SettlementActions.checkVersion(t.root,v);due(t);
            var old=orderLock(t);
            lockInstances(t,wanted,old==null?null:(String)old.get("id"));
            // Re-read eligibility after any wait; direct cross-store/owner ID remains an opaque 404.
            var rows=db.rows(ISSUED+" WHERE i.store_id=? AND i.customer_id=? AND i.coupon_instance_id=? "+USABLE,
                    t.store,t.root.get("customer_id"),wanted);
            if(rows.isEmpty() || claimedByOtherBatch(t)) throw unavailable();
            if(old!=null && !settlement.equals(old.get("settlement_id"))) throw unavailable();
            if(!db.rows("SELECT 1 FROM coupon_settlement_lock WHERE coupon_instance_id=? AND (order_id<>? OR settlement_id<>?) FOR UPDATE",
                    wanted,order,settlement).isEmpty()) throw unavailable(); // foreign expired quotes are restored by sweeper, never silently stolen.
            var row=rows.getFirst();var snapshot=db.decode(row.get("terms_snapshot"));
            var restore=beforeSelection(t,old);
            var quote=SettlementCouponQuote.quote(snapshot,lines(t),original(t),restore);
            if(quote==null) throw unavailable();
            var now=db.now();
            var cutoff=Instant.parse(row.get("valid_until").toString());
            var end=now.plus(window).isBefore(cutoff)?now.plus(window):cutoff;
            if(!end.isAfter(now)) throw unavailable();
            if(old!=null&&wanted.equals(old.get("id"))&&Instant.parse(old.get("lock_expires_at").toString()).isAfter(now))
                throw unavailable(); // fresh key is not a renewal; same key replays the original receipt.
            if(old!=null)delete(t,old); // transaction rollback also restores the original lock on failure.
            String nonce=UUID.randomUUID().toString().replace("-","").toUpperCase(Locale.ROOT);
            db.write("""
INSERT INTO coupon_settlement_lock(store_id,coupon_instance_id,customer_id,entitlement_kind,order_id,settlement_id,lock_token,locked_at,lock_expires_at)
 VALUES(?,?,?,'coupon',?,?,UNHEX(?),?,?)
""",t.store,wanted,t.root.get("customer_id"),order,settlement,nonce,utc(now),utc(end));
            actions.setFinal(t.store,order,settlement,quote.finalReceivable());actions.advance(t.store,order);
            var after=views.staffSettlement(t.store,order,settlement);after.put("coupon_instance_id",wanted);
            return map("settlement",after,"nonce",nonce,"restore_amount",restore.toPlainString(),"lock_expires_at",end.toString(),
                    "coupon_calculation",calculation(quote));
        },ignored->{});
        return map("settlement",receipt.get("settlement"),"coupon_lock_token",bearer(t,receipt.get("nonce").toString()),
                "lock_expires_at",receipt.get("lock_expires_at"));
    }
    public Map<String,Object> release(Actor a,String order,String settlement,JsonNode body,String key,String rid) {
        fields(body,"order_amount_version","coupon_lock_token");
        String v=version(body,"order_amount_version"),token=text(body,"coupon_lock_token",512);
        if(!token.matches("\\S+")) throw Fault.bad();
        var t=target(a.store(),order,settlement);
        return writes.recorded(a,t.store,"settlement.coupon_release",settlement,key,body,rid,null,"order_settlement",t.before,x->settlement,()->{
            SettlementActions.checkVersion(t.root,v);SettlementActions.checkPending(t.root,t.before);
            var old=orderLock(t);
            if(old==null||!settlement.equals(old.get("settlement_id"))||!MessageDigest.isEqual(
                    bearer(t,old.get("nonce").toString()).getBytes(StandardCharsets.UTF_8),token.getBytes(StandardCharsets.UTF_8))) throw unavailable();
            lockInstances(t,(String)old.get("id"));
            restore(t,old);
            return views.staffSettlement(t.store,order,settlement);
        },ignored->{});
    }
    /** Called only in the same transaction as an explicit initial payment or waiver. The root,
     * original settlement and due business facts are already locked. No second discount is posted. */
    void redeem(Actor a,String order,String settlement,Map<String,Object> root,Map<String,Object> before,String token) {
        var t=new Target(a.store(),order,settlement,root,before);
        var old=orderLock(t);
        if(old==null || !settlement.equals(old.get("settlement_id")) || !MessageDigest.isEqual(
                bearer(t,old.get("nonce").toString()).getBytes(StandardCharsets.UTF_8),token.getBytes(StandardCharsets.UTF_8))) throw unavailable();
        String instance=(String)old.get("id");lockInstances(t,instance);
        var rows=db.rows(ISSUED+" WHERE i.store_id=? AND i.customer_id=? AND i.coupon_instance_id=? "+USABLE,t.store,root.get("customer_id"),instance);
        if(rows.isEmpty() || claimedByOtherBatch(t)) throw unavailable();
        var snapshot=db.decode(rows.getFirst().get("terms_snapshot"));
        var original=original(t);
        var receipt=lockReceipt(t,old);
        var automatic=SettlementCouponQuote.quote(snapshot,lines(t),original,receiptAmount(receipt,"restore_amount"));
        var persisted=new BigDecimal(before.get("final_receivable_amount").toString());
        var locked=receipt.path("coupon_calculation");
        if(automatic==null || automatic.finalReceivable().compareTo(persisted)!=0
                || automatic.eligibleSubtotal().compareTo(receiptAmount(locked,"eligible_subtotal"))!=0
                || automatic.exactDiscount().compareTo(receiptAmount(locked,"exact_discount"))!=0
                || automatic.roundedDiscount().compareTo(receiptAmount(locked,"rounded_discount"))!=0) throw unavailable();
        var fact=map("coupon_name",snapshot.get("coupon_name"),"terms",snapshot.get("terms"),
                "original_receivable_amount",original.toPlainString(),"coupon_quoted_amount",automatic.finalReceivable().toPlainString(),
                "coupon_calculation",calculation(automatic),
                "final_receivable_amount",before.get("final_receivable_amount"),"order_amount_version",root.get("version"),"staff_id",a.staff());
        if(db.write("""
INSERT INTO coupon_redemption(store_id,coupon_instance_id,customer_id,order_id,settlement_id,entitlement_kind,calculation_snapshot,coupon_redeemed_at)
 SELECT l.store_id,l.coupon_instance_id,l.customer_id,l.order_id,l.settlement_id,'coupon',?,UTC_TIMESTAMP(3)
 FROM coupon_settlement_lock l JOIN coupon_instance i ON i.store_id=l.store_id AND i.coupon_instance_id=l.coupon_instance_id
 WHERE l.coupon_instance_id=? AND l.store_id=? AND l.order_id=? AND l.settlement_id=? AND l.lock_token=UNHEX(?)
  AND l.lock_expires_at>UTC_TIMESTAMP(3) AND i.valid_from<=UTC_TIMESTAMP(3) AND i.valid_until>UTC_TIMESTAMP(3) AND i.removed_at IS NULL
""",db.encode(fact),instance,t.store,order,settlement,old.get("nonce"))!=1)throw unavailable();
        delete(t,old);
    }
    private static Map<String,Object> calculation(SettlementCouponQuote.Quote q) {
        return map("eligible_subtotal",q.eligibleSubtotal().toPlainString(),
                "exact_discount",q.exactDiscount().toPlainString(),
                "rounded_discount",q.roundedDiscount().toPlainString());
    }
    private void restore(Target t,Map<String,Object> old) {
        var amount=restoreAmount(t,old);
        delete(t,old);actions.setFinal(t.store,t.order,t.settlement,amount);actions.advance(t.store,t.order);
    }
    void expire(String store,String order,String settlement,String nonce) {
        var t=target(store,order,settlement);var old=orderLock(t);
        if(old==null || !settlement.equals(old.get("settlement_id")) || !nonce.equals(old.get("nonce"))
                || Instant.parse(old.get("lock_expires_at").toString()).isAfter(db.now())) return;
        SettlementActions.checkPending(t.root,t.before);
        lockInstances(t,(String)old.get("id"));restore(t,old);
        db.write("""
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,related_request_id,audit_created_at)
 VALUES(?,'system',0,'settlement.coupon_expire','order_settlement',?,?,?,UUID(),UTC_TIMESTAMP(3))
""",store,settlement,db.encode(t.before),db.encode(views.staffSettlement(store,order,settlement)));
    }
}
