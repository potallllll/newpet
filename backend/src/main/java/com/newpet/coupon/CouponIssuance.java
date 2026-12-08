package com.newpet.coupon;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.*;

/** Shared issuance inside the caller's transaction. A coupon never owns or starts a recharge. */
@Component
public class CouponIssuance {
    private final Data db;
    CouponIssuance(Data db){this.db=db;}

    private static SortedMap<String,Integer> lines(JsonNode items){
        if(items==null || !items.isArray() || items.size()>100)throw Fault.bad();
        var lineMap=new TreeMap<String,Integer>(CouponTerms.IDS);
        for(var line:items){
            fields(line,"coupon_template_id","coupon_grant_quantity");
            String id=id(text(line,"coupon_template_id",20));
            int quantity=CouponTerms.positiveInt(line.path("coupon_grant_quantity"));
            if(lineMap.putIfAbsent(id,quantity)!=null)throw Fault.bad();
        }
        return lineMap;
    }
    /** Structural validation only. Saturation permits authorization before reporting business overflow. */
    public int validateGiftLines(JsonNode items){
        return (int)Math.min(201L,lines(items).values().stream().mapToLong(Integer::longValue).sum());
    }
    @Transactional(propagation=Propagation.MANDATORY)
    public void issueRecharge(String storeId,String customerId,String walletAccountId,String rechargeId,JsonNode items){
        Objects.requireNonNull(walletAccountId);Objects.requireNonNull(rechargeId);
        issue(storeId,customerId,walletAccountId,rechargeId,items);
    }
    List<String> issueManual(String store,String customer,JsonNode items){
        return issue(store,customer,null,null,items);
    }

    private record Frozen(String id,int quantity,String snapshot,int days){}
    private List<String> issue(String store,String customer,String wallet,String recharge,JsonNode items){
        var requested=lines(items);
        if(requested.isEmpty())throw Fault.bad();
        if(requested.values().stream().mapToLong(Integer::longValue).sum()>200)throw rule();
        List<Frozen> frozen=new ArrayList<>();
        // Each template is read-only for this transaction. Take all locks in unsigned numeric ID order.
        for(var entry:requested.entrySet()){
            var row=db.one(CouponTerms.SELECT+" AND coupon_template_id=? FOR SHARE",store,entry.getKey());
            if(!CouponTerms.enabled(row.get("coupon_enabled")))throw new Fault(409,"STATE_CONFLICT");
            var terms=CouponTerms.publicTerms(db.decode(row.get("terms_json")));
            if(!terms.path("validity_days").canConvertToInt()||terms.path("validity_days").intValue()<1)throw Fault.unavailable();
            frozen.add(new Frozen(entry.getKey(),entry.getValue(),db.encode(map("coupon_name",row.get("coupon_name"),
                    "terms",terms)),terms.get("validity_days").intValue()));
        }
        var now=utc(db.now());
        var ids=new ArrayList<String>();
        for(var f:frozen){
            var end=expires(now,f.days());
            for(int count=0;count<f.quantity();count++){
                db.write("""
INSERT INTO coupon_instance(store_id,customer_id,coupon_template_id,source_recharge_id,source_wallet_id,
 source_invite_code_id,coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until)
VALUES(?,?,?,?,?,NULL,?,'coupon',?,?,?)
""",store,customer,f.id(),recharge,wallet,recharge==null?"manual_grant":"recharge_gift",f.snapshot(),now,end);
                ids.add(db.lastId());
            }
        }
        return ids;
    }
    static LocalDateTime expires(LocalDateTime now,int days){
        try{
            var end=now.plusDays(days);
            if(end.getYear()>9999)throw rule();
            return end;
        }catch(DateTimeException|ArithmeticException error){throw rule();}
    }
    static Fault rule(){return new Fault(422,"BUSINESS_RULE_VIOLATION");}
}
