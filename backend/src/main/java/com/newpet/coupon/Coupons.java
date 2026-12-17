package com.newpet.coupon;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import com.newpet.wallet.Wallets;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class Coupons {
    private final Data db;
    private final Writes writes;
    private final Pages pages;
    private final Wallets wallets;
    private final CouponIssuance issuer;
    Coupons(Data db,Writes writes,Pages pages,Wallets wallets,CouponIssuance issuer){
        this.db=db;this.writes=writes;this.pages=pages;this.wallets=wallets;this.issuer=issuer;
    }
    private static void owner(Actor a){if(!"merchant_owner".equals(a.role()))throw new Fault(403,"ACTION_FORBIDDEN");}
    private void customer(String store,String customer){
        db.one("SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=? FOR SHARE",store,customer);
    }
    public Map<String,Object> templates(Actor a,String state,String cursor,int size){
        if(state==null)state="active";
        if(!Set.of("active","disabled","all").contains(state))throw Fault.bad();
        if(!state.equals("active"))owner(a);
        String scope="coupon-templates/"+a.store()+"/"+a.role()+"/"+state;
        String filter=switch(state){case "active"->" AND coupon_enabled=TRUE";case "disabled"->" AND coupon_enabled=FALSE";default->"";};
        var rows=db.rows(CouponTerms.SELECT+filter+" AND coupon_template_id>CAST(? AS UNSIGNED) ORDER BY coupon_template.coupon_template_id LIMIT ?",
                a.store(),pages.after(cursor,scope),size+1);
        String next=rows.size()>size?pages.cursor((String)rows.get(size-1).get("coupon_template_id"),scope):null;
        return map("items",rows.stream().limit(size).map(r->CouponTerms.template(db,r)).toList(),"next_cursor",next);
    }
    public Map<String,Object> saveTemplate(Actor a,String target,JsonNode body,String key,String rid){
        owner(a);
        boolean edit=target!=null;
        if(edit)fields(body,"row_version","coupon_name","terms","coupon_enabled","coupon_note");
        else fields(body,"coupon_name","terms","coupon_note");
        String name=text(body,"coupon_name",100),note=CouponTerms.note(body);
        var terms=body.path("terms");
        CouponTerms.check(terms);
        String expected=edit?version(body,"row_version"):null;
        if(edit&&!body.path("coupon_enabled").isBoolean())throw Fault.bad();
        boolean enabled=!edit||body.get("coupon_enabled").booleanValue();
        String store=a.store(),storage=db.encode(map("terms",terms,"coupon_note",note));
        var before=edit?CouponTerms.template(db,db.one(CouponTerms.SELECT+" AND coupon_template_id=? FOR UPDATE",store,target)):null;
        return writes.recorded(a,store,edit?"coupon.template.update":"coupon.template.create",target,key,body,rid,null,
                "coupon_template",before,r->(String)r.get("coupon_template_id"),edit?()->before:null,()->{
                    if(edit&&!expected.equals(before.get("row_version")))throw new Fault(409,"VERSION_CONFLICT");
                    CouponTerms.checkReferences(db,store,terms);
                    String id=target;
                    if(edit){
                        if(name.equals(before.get("coupon_name")) && Objects.equals(note,before.get("coupon_note"))
                                && terms.equals(before.get("terms")) && Objects.equals(enabled,before.get("coupon_enabled")))return before;
                        db.write("""
UPDATE coupon_template SET coupon_name=?,terms_json=?,coupon_enabled=?,row_version=row_version+1
WHERE store_id=? AND coupon_template_id=?
""",name,storage,enabled,store,target);
                    }else{
                        db.write("INSERT INTO coupon_template(store_id,coupon_name,terms_json,coupon_enabled) VALUES(?,?,?,TRUE)",
                                store,name,storage);id=db.lastId();
                    }
                    return CouponTerms.template(db,db.one(CouponTerms.SELECT+" AND coupon_template_id=?",store,id));
                },r->{});
    }
    private static Writes.CanonicalRequest canonical(JsonNode original,String reason){
        ObjectNode normalized=(ObjectNode)original.deepCopy();
        if(reason==null)normalized.remove("audit_reason");else normalized.put("audit_reason",reason);
        return Writes.CanonicalRequest.withReason(normalized,original, "audit_reason");
    }
    public Map<String,Object> grant(Actor a,String customer,JsonNode body,String key,String rid){
        fields(body,"items","audit_reason");
        var items=body.path("items");
        int total=issuer.validateGiftLines(items);
        if(total==0)throw Fault.bad();
        String reason=reason(body,"audit_reason"),store=a.store();
        customer(store,customer);
        var receipt=writes.recorded(a,store,"coupon.grant",customer,key,canonical(body,reason),rid,reason,"store_customer",
                map("coupon_instance_ids",List.of(),"available_count_in_batch",0),r->customer,
                ()->map("coupon_instance_ids",issuer.issueManual(store,customer,items),
                        "available_count_in_batch",total,"coupon_status","available"),r->{});
        return map("coupon_instance_ids",receipt.get("coupon_instance_ids"));
    }
    private static final String STATUS = """
CASE WHEN EXISTS(SELECT 1 FROM coupon_redemption r WHERE r.store_id=i.store_id AND r.coupon_instance_id=i.coupon_instance_id)
 THEN 'used' WHEN i.removed_at IS NOT NULL THEN 'removed'
 WHEN i.valid_until<=UTC_TIMESTAMP(3) OR i.valid_from>UTC_TIMESTAMP(3) THEN 'expired'
 WHEN EXISTS(SELECT 1 FROM coupon_settlement_lock l WHERE l.store_id=i.store_id AND l.coupon_instance_id=i.coupon_instance_id
 AND l.lock_expires_at>UTC_TIMESTAMP(3)) THEN 'locked' ELSE 'available' END
""";
    public Map<String,Object> remove(Actor a,String customer,JsonNode body,String key,String rid){
        fields(body,"coupon_instance_ids","audit_reason");
        var ids=CouponTerms.ids(body.path("coupon_instance_ids"),1);
        String reason=reason(body,"audit_reason"),store=a.store();
        customer(store,customer);
        var receipt=writes.recorded(a,store,"coupon.remove",customer,key,canonical(body,reason),rid,reason,"store_customer",
                map("coupon_instance_ids",ids,"available_count_in_batch",ids.size(),"coupon_status","available"),r->customer,()->{
                    var ordered=ids.stream().sorted(CouponTerms.IDS).toList();
                    // Lock parents first. Child lock/redemption FKs also serialize inserts on the same parents.
                    // Separate fresh reads after every lock is held: a SELECT that waited can have a stale subquery snapshot.
                    for(var id:ordered)db.one("""
SELECT coupon_instance_id FROM coupon_instance WHERE store_id=? AND customer_id=? AND coupon_instance_id=? FOR UPDATE
""",store,customer,id);
                    String marks=String.join(",",Collections.nCopies(ordered.size(),"?"));
                    var args=new ArrayList<Object>();args.add(store);args.add(customer);args.addAll(ordered);
                    // One read timestamp for the entire batch; all parents are already exclusively locked.
                    var states=db.rows("SELECT "+STATUS+" AS coupon_status FROM coupon_instance i"
                            +" WHERE i.store_id=? AND i.customer_id=? AND i.coupon_instance_id IN ("+marks+")",args.toArray());
                    if(states.size()!=ids.size() || states.stream().anyMatch(r->!"available".equals(r.get("coupon_status"))))
                        throw new Fault(409,"STATE_CONFLICT");
                    db.write("UPDATE coupon_instance SET removed_at=UTC_TIMESTAMP(3),row_version=row_version+1"
                            +" WHERE store_id=? AND customer_id=? AND coupon_instance_id IN ("+marks+")",args.toArray());
                    return map("coupon_instance_ids",ids,"available_count_in_batch",0,"coupon_status","removed");
                },r->{});
        return map("coupon_instance_ids",receipt.get("coupon_instance_ids"));
    }
    public Map<String,Object> staff(Actor a,String customer,String cursor,int size){
        customer(a.store(),customer);
        return instances(a.store(),customer,"staff-coupons/"+a.store()+"/"+a.staff()+"/"+customer,cursor,size);
    }
    public Map<String,Object> own(Actor a,String store,String cursor,int size){
        String customer=wallets.ownCustomer(a,store);
        return instances(store,customer,"own-coupons/"+store+"/"+a.user()+"/"+customer,cursor,size);
    }
    private Map<String,Object> instances(String store,String customer,String scope,String cursor,int size){
        String after=pages.after(cursor,scope);
        if(customer==null)return map("items",List.of(),"next_cursor",null);
        var rows=db.rows("""
SELECT CAST(i.coupon_instance_id AS CHAR) coupon_instance_id,CAST(i.coupon_template_id AS CHAR) coupon_template_id,
 i.entitlement_kind,i.coupon_source_type,i.valid_from,i.valid_until,i.terms_snapshot,
"""+STATUS+"""
 AS coupon_status FROM coupon_instance i WHERE i.store_id=? AND i.customer_id=?
 AND i.coupon_instance_id>CAST(? AS UNSIGNED) ORDER BY i.coupon_instance_id LIMIT ?
""",store,customer,after,size+1);
        String next=rows.size()>size?pages.cursor((String)rows.get(size-1).get("coupon_instance_id"),scope):null;
        if(rows.size()>size)rows=rows.subList(0,size);
        for(var row:rows){
            var snapshot=db.decode(row.remove("terms_snapshot"));
            var name=snapshot.path("coupon_name");
            if(!name.isTextual() || name.textValue().isBlank())throw Fault.unavailable();
            boolean ordinary="coupon".equals(row.get("entitlement_kind"));
            row.put("coupon_name",name.textValue());
            row.put("terms",ordinary?CouponTerms.publicTerms(snapshot):null);
            row.put("invite_code_activity_description",ordinary?null:snapshot.path("invite_code_activity_description").textValue());
        }
        return map("items",rows,"next_cursor",next);
    }
}
