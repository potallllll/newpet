package com.newpet.wallet;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import com.newpet.coupon.CouponIssuance;
import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class Wallets {
    private static final BigDecimal ZERO = new BigDecimal("0.00");
    private static final BigDecimal MAX = new BigDecimal("99999999999999999.99");
    private static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");
    private static final String EVENT = "wallet.recharged";
    private static final String ACCOUNT = """
SELECT CAST(wallet_account_id AS CHAR) wallet_id,CAST(row_version AS CHAR) row_version,
 principal_balance,bonus_balance FROM wallet_account WHERE store_id=? AND customer_id=?
""";
    private static final String RECHARGE = """
SELECT CAST(r.recharge_id AS CHAR) recharge_id,CAST(w.customer_id AS CHAR) customer_id,
 CAST(r.recharge_paid_amount AS CHAR) recharge_paid_amount,CAST(r.recharge_bonus_amount AS CHAR) recharge_bonus_amount,
 r.occurred_at,r.created_at,r.gift_note wallet_note
FROM wallet_recharge r JOIN wallet_account w ON w.store_id=r.store_id AND w.wallet_account_id=r.wallet_account_id
JOIN store_customer c ON c.store_id=w.store_id AND c.customer_id=w.customer_id WHERE r.store_id=?
""";
    private final Data db;
    private final Pages pages;
    private final Writes writes;

    private final CouponIssuance issuance;

    Wallets(Data db, Pages pages, Writes writes, CouponIssuance issuance) {
        this.db=db; this.pages=pages; this.writes=writes; this.issuance=issuance;
    }

    private static String national(String s) { return s.startsWith("+86") ? s.substring(3) : s; }

    public String ownCustomer(Actor a,String store) {
        db.one("SELECT 1 FROM store WHERE store_id=? AND store_status='active' FOR SHARE",store);
        var found=db.rows("""
SELECT CAST(customer_id AS CHAR) id FROM store_customer
WHERE store_id=? AND platform_user_id=? AND binding_state='bound' FOR SHARE
""",store,a.user());
        if(!found.isEmpty()) return (String)found.getFirst().get("id");
        String mobile=(String)db.one("SELECT verified_mobile FROM platform_user WHERE platform_user_id=?",a.user()).get("verified_mobile");
        if(mobile==null && a.selfReported())return null; // Never match unverified contact to pre-existing assets.
        if(mobile==null||mobile.isBlank()) throw new Fault(401,"AUTH_REQUIRED");
        if(!db.rows("SELECT 1 FROM store_customer WHERE store_id=? AND customer_contact_mobile IN (?,?) FOR SHARE",
                    store,mobile,national(mobile)).isEmpty()) throw new Fault(409,"CUSTOMER_LINK_REQUIRED");
        return null;
    }
    private void staffCustomer(String store,String customer,boolean write) {
        db.one("SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=?"
                +(write?" FOR UPDATE":" FOR SHARE"),store,customer);
    }
    private Map<String,Object> account(String store,String customer,boolean write) {
        if(customer==null)return Map.of();
        return db.rows(ACCOUNT+(write?" FOR UPDATE":""),store,customer).stream().findFirst().orElse(Map.of());
    }
    private static BigDecimal amount(Map<String,Object> row,String name) {
        return (BigDecimal)row.getOrDefault(name,ZERO);
    }
    private int coupons(String store,String customer) {
        if(customer==null)return 0;
        return ((Number)db.one("""
SELECT COUNT(*) n FROM coupon_instance i WHERE i.store_id=? AND i.customer_id=? AND i.entitlement_kind='coupon'
 AND i.removed_at IS NULL AND i.valid_from<=UTC_TIMESTAMP(3) AND i.valid_until>UTC_TIMESTAMP(3)
 AND NOT EXISTS(SELECT 1 FROM coupon_redemption r WHERE r.store_id=i.store_id AND r.coupon_instance_id=i.coupon_instance_id)
 AND NOT EXISTS(SELECT 1 FROM coupon_settlement_lock l WHERE l.store_id=i.store_id
    AND l.coupon_instance_id=i.coupon_instance_id AND l.lock_expires_at>UTC_TIMESTAMP(3))
""",store,customer).get("n")).intValue();
    }
    private Map<String,Object> view(String store,String customer,boolean staff) {
        var row=account(store,customer,false);
        var p=amount(row,"principal_balance"); var b=amount(row,"bonus_balance");
        var result=map("principal_balance",p.toPlainString(),"bonus_balance",b.toPlainString(),
                "available_balance",p.add(b).toPlainString(),"available_coupon_count",coupons(store,customer));
        if(staff){result.put("customer_id",customer); result.put("row_version",row.get("row_version"));}
        return result;
    }
    public Map<String,Object> own(Actor a,String store) { return view(store,ownCustomer(a,store),false); }
    public Map<String,Object> staff(Actor a,String customer) {
        staffCustomer(a.store(),customer,false); return view(a.store(),customer,true);
    }

    private void position(String cursor,String scope,String columns,StringBuilder where,List<Object> args) {
        if(cursor==null)return;
        var p=pages.verifiedPosition(cursor,scope).split("~",-1);
        if(p.length!=2)throw Fault.bad();
        where.append(" AND (").append(columns).append(")<(?,CAST(? AS UNSIGNED))");
        args.add(utc(instant(p[0])));args.add(id(p[1]));
    }
    private Map<String,Object> page(List<Map<String,Object>> rows,int size,String scope,String idKey) {
        String next=null;
        if(rows.size()>size){
            rows=rows.subList(0,size);var last=rows.getLast();
            next=pages.cursor(last.get("created_at")+"~"+last.get(idKey),scope);
        }
        return map("items",rows,"next_cursor",next);
    }
    public Map<String,Object> ledger(Actor a,String store,String cursor,int size) {
        String customer=ownCustomer(a,store),scope="wallet-ledger/"+a.user()+"/"+store+"/"+customer;
        var filter=new StringBuilder();List<Object> args=new ArrayList<>();
        position(cursor,scope,"l.created_at,l.balance_ledger_id",filter,args);
        if(customer==null)return page(List.of(),size,scope,"balance_ledger_id");
        args.addFirst(customer);args.addFirst(store);args.add(size+1);
        return page(db.rows("""
SELECT CAST(l.balance_ledger_id AS CHAR) balance_ledger_id,l.event_kind balance_change_type,
 CAST(l.principal_delta+l.bonus_delta AS CHAR) balance_delta,CAST(l.principal_delta AS CHAR) principal_delta,
 CAST(l.bonus_delta AS CHAR) bonus_delta,CAST(l.principal_after+l.bonus_after AS CHAR) balance_after,
 l.occurred_at,l.created_at,CAST(o.order_id AS CHAR) order_id
FROM wallet_ledger l JOIN wallet_account w ON w.store_id=l.store_id AND w.wallet_account_id=l.wallet_account_id
LEFT JOIN payment_record p ON l.event_kind='consumption' AND p.store_id=l.store_id
 AND p.customer_id=w.customer_id AND p.payment_record_id=l.fact_id
LEFT JOIN refund_record f ON l.event_kind='consumption_refund' AND f.store_id=l.store_id AND f.refund_record_id=l.fact_id
LEFT JOIN consumption_order o ON o.store_id=l.store_id AND o.customer_id=w.customer_id
 AND o.order_id=COALESCE(p.order_id,f.order_id)
WHERE l.store_id=? AND w.customer_id=?
"""+filter+" ORDER BY l.created_at DESC,l.balance_ledger_id DESC LIMIT ?",args.toArray()),size,scope,"balance_ledger_id");
    }
    private Map<String,Object> gifts(String store,Map<String,Object> r) {
        r.put("recharge_bonus_coupon_items",db.rows("""
SELECT CAST(i.coupon_template_id AS CHAR) coupon_template_id,COUNT(*) coupon_grant_quantity
FROM coupon_instance i WHERE i.store_id=? AND i.source_recharge_id=? AND i.coupon_source_type='recharge_gift'
GROUP BY i.coupon_template_id ORDER BY i.coupon_template_id
""",store,r.get("recharge_id")));return r;
    }
    public Map<String,Object> list(Actor a,String customer,String mobile,String first,String last,String cursor,int size) {
        String store=a.store();
        if(customer!=null)staffCustomer(store,customer,false);
        if(mobile!=null&&(mobile.isBlank()||mobile.codePointCount(0,mobile.length())>24))throw Fault.bad();
        LocalDate from=first==null?null:date(first),to=last==null?null:date(last);
        if(from!=null&&(from.getYear()<1000||from.getYear()>9998)||to!=null&&(to.getYear()<1000||to.getYear()>9998)
                ||from!=null&&to!=null&&from.isAfter(to))throw Fault.bad();
        String scope="staff-recharges/"+db.encode(Arrays.asList(store,a.staff(),customer,mobile,first,last));
        var filter=new StringBuilder();List<Object> args=new ArrayList<>();args.add(store);
        if(customer!=null){filter.append(" AND w.customer_id=?");args.add(customer);}
        if(mobile!=null){
            String n=national(mobile.strip());filter.append(" AND c.customer_contact_mobile IN (?,?,?)");
            args.add(mobile.strip());args.add(n);args.add(n.matches("1[0-9]{10}")?"+86"+n:n);
        }
        if(from!=null){filter.append(" AND r.created_at>=?");args.add(utc(from.atStartOfDay(ZONE).toInstant()));}
        if(to!=null){filter.append(" AND r.created_at<?");args.add(utc(to.plusDays(1).atStartOfDay(ZONE).toInstant()));}
        position(cursor,scope,"r.created_at,r.recharge_id",filter,args);args.add(size+1);
        var rows=db.rows(RECHARGE+filter+" ORDER BY r.created_at DESC,r.recharge_id DESC LIMIT ?",args.toArray());
        rows.stream().limit(size).forEach(r->gifts(store,r));return page(rows,size,scope,"recharge_id");
    }

    public Map<String,Object> recharge(Actor a,String customer,JsonNode body,String key,String rid,boolean allowWrite) {
        fields(body,"row_version","recharge_paid_amount","recharge_bonus_amount","recharge_bonus_coupon_items",
                    "payment_method","occurred_at","wallet_note");
        if(!body.has("row_version")||key==null||!key.matches("[A-Za-z0-9][A-Za-z0-9._:-]{7,127}"))throw Fault.bad();
        String version=body.get("row_version").isNull()?null:version(body,"row_version");
        var paid=positiveMoney(body,"recharge_paid_amount");
        var bonus=body.has("recharge_bonus_amount")?money(body,"recharge_bonus_amount"):ZERO;
        String method=text(body,"payment_method",16);
        if(!Set.of("wechat","alipay","cash","other").contains(method))throw Fault.bad();
        Instant occurred=instant(text(body,"occurred_at",64));
        if(occurred.isAfter(db.now())||occurred.atOffset(ZoneOffset.UTC).getYear()<1000)throw Fault.bad();
        var items=body.get("recharge_bonus_coupon_items");
        // An omitted list is empty; explicit null, duplicate template IDs and malformed lines are not.
        int giftCount=items==null?0:issuance.validateGiftLines(items);
        String raw=null;
        if(body.has("wallet_note")){
            var v=body.get("wallet_note");
            if(!v.isTextual()||v.textValue().codePointCount(0,v.textValue().length())>255)throw Fault.bad();
            raw=v.textValue().strip();
        }
        boolean hasGift=giftCount>0||bonus.signum()>0;
        if(!hasGift&&raw!=null&&blankText(raw))throw Fault.bad();
        boolean missingGiftNote=hasGift&&(raw==null||blankText(raw));
        String store=a.store();
        if(missingGiftNote||giftCount>200||!allowWrite){
            // Rejection only: never identify a foreign customer via note, quantity or gate errors.
            staffCustomer(store,customer,false);
            if(missingGiftNote)throw new Fault(422,"REQUIRED_GIFT_NOTE");
            if(giftCount>200)throw new Fault(422,"BUSINESS_RULE_VIOLATION");
            throw new Fault(503,"DEPENDENCY_UNAVAILABLE","RECHARGE_RECORDING_NOT_OPEN");
        }
        // Lock the owning customer directly before the wallet, including the no-wallet case.
        staffCustomer(store,customer,true);
        final String note=raw;
        var before=new LinkedHashMap<String,Object>();
        return writes.recorded(a,store,EVENT,customer,key,body,rid,note,"wallet_recharge",before,
            r->(String)r.get("recharge_id"),()->{
                var old=account(store,customer,true);
                if(!Objects.equals(version,old.get("row_version")))throw new Fault(409,"VERSION_CONFLICT");
                var p=amount(old,"principal_balance");var b=amount(old,"bonus_balance");
                var newP=p.add(paid);var newB=b.add(bonus);
                if(newP.add(newB).compareTo(MAX)>0)throw new Fault(422,"BUSINESS_RULE_VIOLATION");
                before.putAll(map("principal_balance",p.toPlainString(),"bonus_balance",b.toPlainString(),"row_version",version));
                String wallet=(String)old.get("wallet_id");
                if(wallet==null){
                    db.write("INSERT INTO wallet_account(store_id,customer_id,principal_balance,bonus_balance) VALUES(?,?,?,?)",
                             store,customer,newP,newB);wallet=db.lastId();
                }else db.write("UPDATE wallet_account SET principal_balance=?,bonus_balance=?,row_version=row_version+1"
                             +" WHERE store_id=? AND wallet_account_id=?",newP,newB,store,wallet);
                var now=utc(db.now());
                db.write("""
INSERT INTO wallet_recharge(store_id,wallet_account_id,recharge_paid_amount,recharge_bonus_amount,
 payment_method,gift_note,occurred_at,created_at,staff_id) VALUES(?,?,?,?,?,?,?,?,?)
""",store,wallet,paid,bonus,method,note,utc(occurred),now,a.staff());
                String recharge=db.lastId();
                db.write("""
INSERT INTO wallet_ledger(store_id,wallet_account_id,event_kind,fact_id,principal_before,bonus_before,
 principal_delta,bonus_delta,occurred_at,created_at) VALUES(?,?,'recharge',?,?,?,?,?,?,?)
""",store,wallet,recharge,p,b,paid,bonus,utc(occurred),now);
                if(bonus.signum()>0)db.write("""
INSERT INTO wallet_bonus_allocation(store_id,wallet_account_id,recharge_id,balance_ledger_id,delta_amount) VALUES(?,?,?,?,?)
""",store,wallet,recharge,db.lastId(),bonus);
                // Only a new receipt reaches this callback. The caller's transaction owns both
                // source rows; a template failure rolls back money, ledger, coupons and receipt.
                if(giftCount>0) issuance.issueRecharge(store,customer,wallet,recharge,items);
                return gifts(store,db.one(RECHARGE+" AND r.recharge_id=?",store,recharge));
            },r->{
                String recharge=(String)r.get("recharge_id");
                db.write("""
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,?,?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""",store,EVENT+":"+recharge,EVENT,recharge,db.encode(map("recharge_id",recharge)));
            });
    }
}
