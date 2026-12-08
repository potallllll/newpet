"""Local C foundation ONLY. Real HTTP/MySQL, issued ordinary-coupon fixtures, no settlement posting."""
import json
from verify_k2 import http_client, main
from verify_m3_1_b import eventually, race, choice

S=910001

def test(base, sql, start):
    api=http_client(base,set())
    a=api("exchangeWeChat","POST","/auth/wechat/exchange",audience="staff",body={"wx_login_code":"local-owner"})
    if a["state"]=="mobile_required":
        a=api("verifyWeChatPhone","POST","/auth/wechat/phone",audience="staff",token=a["challenge_token"],body={"wx_phone_code":"local-owner-phone"})
    who=dict(audience="staff",token=a["access_token"])
    # Seed the B dependency as *fixtures*, not as claims about its issuing path; never seed a lock or payment.
    sql("""INSERT INTO coupon_template(coupon_template_id,store_id,coupon_name,terms_json,coupon_enabled)
 VALUES(720001,910001,'template renamed and disabled',JSON_OBJECT(),false)""")
    def coupon(i,typ="direct_discount",cat="wash",**fields):
        terms={"coupon_type":typ,"validity_days":5,"applicable_scope":{"business_types":[cat]},**fields}
        snap=json.dumps({"coupon_name":"issued name","terms":terms})
        sql(f"""INSERT INTO coupon_instance(coupon_instance_id,store_id,customer_id,coupon_template_id,coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until)
 VALUES({i},{S},{S},720001,'manual_grant','coupon','{snap}',UTC_TIMESTAMP(3)-INTERVAL 1 DAY,UTC_TIMESTAMP(3)+INTERVAL 1 DAY)""")
    coupon(720001,discount_amount="12.00");coupon(720002,discount_amount="200.00")
    coupon(720003,cat="other",discount_amount="4.00")
    coupon(720004,typ="full_reduction",discount_amount="4.00",minimum_spend="101.00")
    coupon(720005,typ="percentage_discount",discount_rate="0.8",max_discount_amount="5.00")
    coupon(720006,cat="boarding",discount_amount="10.00");coupon(720007,cat="boarding",discount_amount="20.00")
    def target(i,typ):
        sql(f"""INSERT INTO consumption_order(order_id,store_id,customer_id,order_type,order_status,source_channel,occurred_at,created_at)
 VALUES({i},{S},{S},'{typ}','open','store',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))""")
    def settlement(order,i,scope):
        sql(f"""INSERT INTO order_settlement(settlement_id,store_id,order_id,settlement_scope,settlement_status,original_receivable_amount,final_receivable_amount,created_at)
 VALUES({i},{S},{order},'{scope}','pending',100,93,UTC_TIMESTAMP(3))""")
    def wash(i):
        target(i,"wash_groom");settlement(i,i,"whole_order")
        sql(f"""INSERT INTO consumption_order_item(order_item_id,store_id,customer_id,order_id,store_pet_id,service_item_id,item_kind,requested_quantity,
 confirmed_quantity,item_original_unit_price,item_original_amount,item_snapshot) VALUES({i},{S},{S},{i},{S},{S},'service',1,1,100,100,
 JSON_OBJECT('business_item_category','wash'));
 INSERT INTO service_record(store_id,order_id,order_item_id,store_pet_id,service_type,service_internal_status)
 VALUES({S},{i},{i},{S},'wash','completed')""")
    wash(730001);wash(730002)
    target(730003,"boarding")
    for i in [731003,731004]:
        settlement(730003,i,"boarding_batch")
        sql(f"""INSERT INTO consumption_order_item(order_item_id,store_id,customer_id,order_id,store_pet_id,item_kind,requested_quantity,
 confirmed_quantity,item_original_unit_price,item_original_amount,item_snapshot) VALUES({i},{S},{S},730003,{S},'boarding',1,1,100,100,JSON_OBJECT());
 INSERT INTO boarding_stay(boarding_id,store_id,order_id,customer_id,order_item_id,store_pet_id,boarding_status,check_in_at,expected_checkout_at,
 actual_checkout_at,boarding_checkout_confirmed_at,boarding_billable_nights,intake_details) VALUES({i},{S},730003,{S},{i},{S},'checked_out',
 UTC_TIMESTAMP(3)-INTERVAL 1 DAY,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),1,JSON_OBJECT());
 INSERT INTO boarding_settlement_item(store_id,order_id,settlement_id,boarding_id,order_item_id,rate_snapshot,nights_snapshot)
 VALUES({S},730003,{i},{i},{i},100,1)""")
    def path(o,s=None):return f"/staff/orders/{o}/settlements/{s or o}"
    def ls(o,query="",s=None,**kw):return api("listSettlementCoupons","GET",path(o,s)+"/available-coupons"+query,**who,**kw)
    def lock(o,k,v,c,s=None,**kw):return api("lockSettlementCoupon","PUT",path(o,s)+"/coupon-lock",body={"coupon_instance_id":str(c),"order_amount_version":str(v)},key=k,**who,**kw)
    def release(o,k,v,t,s=None,**kw):return api("releaseSettlementCoupon","POST",path(o,s)+"/release-coupon-lock",body={"coupon_lock_token":t,"order_amount_version":str(v)},key=k,**who,**kw)
    def facts(s):
        return sql(f"SELECT CONCAT_WS(',',original_receivable_amount,final_receivable_amount,manual_adjustment_amount,settlement_status) FROM order_settlement WHERE settlement_id={s}")
    assert [x["coupon_instance_id"] for x in ls(730001)["items"]]==["720001","720002","720005"]
    page=ls(730001,"?limit=1"); assert page["items"][0]["coupon_name"]=="issued name"
    assert [x["coupon_instance_id"] for x in ls(730001,"?cursor="+page["next_cursor"])["items"]]==["720002","720005"]
    ls(730002,"?cursor="+page["next_cursor"],want=400,error="INVALID_REQUEST")
    ls(730001,s=730002,want=404,error="NOT_FOUND")
    r=lock(730001,"fixture-lock01",1,720001);t=r["coupon_lock_token"]
    assert r["settlement"]["coupon_instance_id"]=="720001" and facts(730001)=="100.00,88.00,-12.00,pending"
    assert lock(730001,"fixture-lock01",1,720001)==r
    lock(730001,"fixture-lock01",1,720002,want=409,error="IDEMPOTENCY_CONFLICT")
    assert t not in sql("SELECT CONCAT(old_state,new_state) FROM audit_log WHERE action_key='settlement.coupon_lock'")
    lock(730001,"fixture-invalid",2,720003,want=422,error="COUPON_UNAVAILABLE")
    assert facts(730001)=="100.00,88.00,-12.00,pending"
    release(730001,"fixture-wrong",2,"wrong",want=422,error="COUPON_UNAVAILABLE")
    changed=lock(730001,"fixture-switch",2,720005)
    assert facts(730001)=="100.00,95.00,-5.00,pending"  # not 88-5; re-quote from original, never stack.
    release(730001,"fixture-oldkey",3,t,want=422,error="COUPON_UNAVAILABLE")
    released=release(730001,"fixture-release",3,changed["coupon_lock_token"])
    assert release(730001,"fixture-release",3,changed["coupon_lock_token"])==released
    assert facts(730001)=="100.00,93.00,-7.00,pending"
    zero=lock(730001,"fixture-zero1",4,720002)
    assert facts(730001)=="100.00,0.00,-100.00,pending"
    release(730001,"fixture-zero2",5,zero["coupon_lock_token"])
    # Different orders, same instance: one success; serialize on coupon_instance; no payment or redemption.
    contested=race(lambda:choice(lambda:lock(730001,"contest-order1",6,720001),{(422,"COUPON_UNAVAILABLE")}),
                   lambda:choice(lambda:lock(730002,"contest-order2",1,720001),{(422,"COUPON_UNAVAILABLE")}))
    assert sum(ok for ok,_ in contested)==1
    win=0 if contested[0][0] else 1
    o,v=(730001,7) if win==0 else (730002,2)
    release(o,"contest-release",v,contested[win][1]["coupon_lock_token"])
    # Same order, different boarding batch, different instances: one ordinary coupon across BOTH batches.
    b=lock(730003,"boarding-lock",1,720006,s=731003)
    assert ls(730003,s=731004)["items"]==[]
    assert facts(731003)=="100.00,90.00,-10.00,pending" and facts(731004)=="100.00,93.00,-7.00,pending"
    lock(730003,"boarding-other",2,720007,s=731004,want=422,error="COUPON_UNAVAILABLE")
    release(730003,"boarding-release",2,b["coupon_lock_token"],s=731003)
    assert facts(731003)==facts(731004)=="100.00,93.00,-7.00,pending"
    # A full-reduction boarding coupon cannot add a different checkout batch's base to meet its threshold.
    coupon(720008,typ="full_reduction",cat="boarding",discount_amount="10.00",minimum_spend="101.00")
    for batch in [731003,731004]:
        assert "720008" not in [row["coupon_instance_id"] for row in ls(730003,s=batch)["items"]]
        lock(730003,"board-threshold-"+str(batch),3,720008,s=batch,want=422,error="COUPON_UNAVAILABLE")
    coupon(720009,discount_amount="10.00")
    sql("UPDATE coupon_instance SET valid_until=UTC_TIMESTAMP(3)+INTERVAL 6 SECOND WHERE coupon_instance_id=720009")
    before=int(sql("SELECT order_amount_version FROM consumption_order WHERE order_id=730002"))
    short=lock(730002,"expiring-lock",before,720009)
    assert sql("SELECT l.lock_expires_at=i.valid_until FROM coupon_settlement_lock l JOIN coupon_instance i USING(coupon_instance_id) WHERE i.coupon_instance_id=720009")=="1"
    eventually(lambda:facts(730002),lambda x:x=="100.00,93.00,-7.00,pending","expire + restore previous quote",timeout=22)
    assert lock(730002,"expiring-lock",before,720009)==short  # immutable historic receipt; must not re-lock.
    assert sql("SELECT COUNT(*) FROM coupon_settlement_lock")=="0"
    # V001 stock + real M3.1-B counter/cancellation paths; no coupon receipt recorded as payment.
    from verify_m3_1_b import Shop, order_id, line
    shop=Shop(base,sql);who.update(shop.owner)
    sku=shop.create_sku("c-foundation",3)["sku_id"]
    product=shop.write("createCounterProductOrder","/staff/product-orders","c-foundation-counter",
                       {"customer_id":str(S),"items":[line(sku,2)],"final_receivable_amount":"19.00"},want=201)
    po=order_id(product);ps=product["settlements"][0]["settlement_id"]
    coupon(720011,cat="product",discount_amount="4.00")
    lock(po,"product-coupon-key",product["order_amount_version"],720011,s=ps)
    view=shop.staff_order(po)
    assert view["settlements"][0]["coupon_instance_id"]=="720011" and facts(ps)=="20.00,16.00,-4.00,pending"
    cancelled=shop.cancel(view,"c-foundation-cancel")
    assert cancelled["settlements"][0]["coupon_instance_id"] is None and facts(ps)=="20.00,19.00,-1.00,cancelled"
    shop.stock(sku,(3,0,3))
    assert sql("SELECT COUNT(*) FROM coupon_settlement_lock")=="0"
    # Deterministically exercise the gap AFTER DB expiry and BEFORE the cleanup worker.
    start(overrides={"NEWPET_COUPONFOUNDATION_SWEEPINITIALDELAY":"1h"})
    who.update(shop.login("staff","owner"))
    wash(739999)
    stale=lock(739999,"before-sweep-zero",1,720002)
    sql("""UPDATE coupon_settlement_lock SET locked_at=UTC_TIMESTAMP(3)-INTERVAL 3 SECOND,
 lock_expires_at=UTC_TIMESTAMP(3)-INTERVAL 1 SECOND WHERE coupon_instance_id=720002""")
    api("confirmWaiver","POST",path(739999)+"/waive",body={"order_amount_version":"2","waiver_reason":"not a free order"},
        key="before-sweep-waive",**who,want=422,error="COUPON_UNAVAILABLE")
    assert facts(739999)=="100.00,0.00,-100.00,pending"
    release(739999,"before-sweep-release",2,stale["coupon_lock_token"])
    assert facts(739999)=="100.00,93.00,-7.00,pending"
    for table in ["payment_record","payment_split","coupon_redemption","wallet_ledger","wallet_bonus_allocation"]:
        assert sql("SELECT COUNT(*) FROM "+table)=="0",table
    print("C foundation PASS: 3 contract-validated HTTP operations, immutable snapshots, R09-01, replace/release/replay,"
          " zero is not waiver, two-order contention, original-order boarding guard, strict expiry and no financial writes.")

if __name__=="__main__":
    main(test,None,server_control=True,server_env={"NEWPET_COUPONFOUNDATION_ENABLED":"true","NEWPET_COUPONFOUNDATION_SWEEPDELAY":"300ms"})
