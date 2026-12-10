"""Read-only consumption history against the standard disposable K2 fixture (no production data)."""
import json
from urllib.parse import urlencode
from verify_k2 import http_client, main

BASE = "/customer/stores/910001"
OP = "listOwnConsumptionHistory"
MAX = 18446744073709551615


def exercise(endpoint, sql):
    seen = set()
    send = http_client(endpoint, seen)
    def login(name, audience):
        r = send("exchangeWeChat","POST","/auth/wechat/exchange",audience=audience,
                 body={"wx_login_code":"local-"+name})
        if r["state"] == "mobile_required":
            r = send("verifyWeChatPhone","POST","/auth/wechat/phone",audience=audience,token=r["challenge_token"],
                     body={"wx_phone_code":"local-"+name+"-phone"})
        return {"token":r["access_token"],"audience":audience}
    me, staff, fresh = login("customer","customer"),login("owner","staff"),login("new","customer")
    def hist(q="", actor=me, store="910001", **kw):
        return send(OP,"GET",f"/customer/stores/{store}/consumption-history"+("?" + q if q else ""),**actor,**kw)
    def err(q,status,code,**kw):
        return hist(q,want=status,error=code,**kw)
    def legacy(op,path): return send(op,"GET",BASE+path,**me)
    def keys(p):
        return [(x["history_type"], x["order"]["order_id"] if x["history_type"]=="order"
                 else x["coupon_instance_id"]) for x in p["items"]]
    def bad(q,**kw): return err(q,400,"INVALID_REQUEST",**kw)
    assert hist() == {"items":[],"next_cursor":None}
    assert hist(actor=fresh) == {"items":[],"next_cursor":None}
    err("",401,"AUTH_REQUIRED",actor={})
    err("",403,"APP_AUDIENCE_MISMATCH",actor=staff)
    err("",404,"NOT_FOUND",store="921999")
    for q in ("order_type=other","order_type=","limit=0","limit=51","limit=3.5","limit=-1",
              "limit=%2B5","cursor=x","limit=1&limit=4","store_id=910001","customer_id=1"):
        bad(q)
    sql("""INSERT INTO store(store_id,merchant_id,store_name,store_address,registered_mobile,
           store_business_hours,store_temporary_closures,created_at)
           SELECT 922001,922001,'other','fixture','+8619900990002',store_business_hours,JSON_ARRAY(),UTC_TIMESTAMP(3)
           FROM store WHERE store_id=910001;
           INSERT INTO store_customer(customer_id,store_id,customer_name,binding_state,created_at)
           VALUES(922001,922001,'elsewhere','unbound',UTC_TIMESTAMP(3))""")
    assert hist(store="922001") == {"items":[],"next_cursor":None}
    sql("UPDATE store SET store_status='deactivated' WHERE store_id=922001")
    a=err("",404,"NOT_FOUND",store="922001"); b=err("",404,"NOT_FOUND",store="922777")
    assert {k:v for k,v in a.items() if k!="request_id"} == {k:v for k,v in b.items() if k!="request_id"}
    sql("UPDATE store SET store_status='active' WHERE store_id=922001")
    agent_id = send("getSessionContext","GET","/auth/session",**fresh)["platform_user_id"]
    sql(f"""INSERT INTO store_customer(customer_id,store_id,customer_contact_mobile,customer_name,binding_state,created_at)
      SELECT 922003,910001,verified_mobile,'binding fixture','unbound',UTC_TIMESTAMP(3)
      FROM platform_user WHERE platform_user_id={agent_id}""")
    err("",409,"CUSTOMER_LINK_REQUIRED",actor=fresh)
    assert sql("SELECT binding_state FROM store_customer WHERE customer_id=922003") == "unbound"
    sql(f"UPDATE store_customer SET binding_state='bound',platform_user_id={agent_id} WHERE customer_id=922003")
    print("PASS real 200/400/401/403/404/409, correlated private headers, neutral 404 and no GET binding",flush=True)

    stamp="TIMESTAMP(UTC_DATE()-INTERVAL 1 DAY,'09:12:30.125')"
    def order(i, typ, stamp, cust=910001, store=910001):
        sql(f"""INSERT INTO consumption_order(order_id,store_id,customer_id,order_type,order_status,
              source_channel,occurred_at,created_at) VALUES({i},{store},{cust},'{typ}','open','fixture',{stamp},{stamp})""")
    order(9,"product",stamp); order(10,"boarding",stamp)
    order(922021,"wash_groom",stamp,cust=922003); order(922022,"product",stamp,cust=922001,store=922001)
    for i in range(101,151): order(i,"independent_care","'2020-01-01 00:00:00.123'")
    order(MAX-1,"product",stamp); order(MAX,"wash_groom",stamp)
    sql(f"""INSERT INTO order_settlement(settlement_id,store_id,order_id,settlement_scope,settlement_status,
       original_receivable_amount,final_receivable_amount,settled_at,created_at) VALUES
       (922011,910001,10,'boarding_batch','paid',60,50,UTC_TIMESTAMP(3),{stamp}),
       (922012,910001,10,'boarding_batch','paid',35,30,UTC_TIMESTAMP(3),{stamp}),
       (922013,910001,9,'whole_order','pending',NULL,NULL,NULL,{stamp});
       INSERT INTO payment_record(store_id,order_id,customer_id,settlement_id,record_kind,total_payment_amount,
         payment_occurred_at,payment_confirmed_at,payment_confirmed_by_staff_id) VALUES
         (910001,10,910001,922011,'initial_settlement',50,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),910001),
         (910001,10,910001,922012,'initial_settlement',30,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),910001);
       INSERT INTO refund_record(store_id,order_id,settlement_id,refund_requested_amount,refund_reason,
         refunded_at,refund_recorded_at,refund_recorded_by_staff_id) VALUES
         (910001,10,922011,3,'fixture',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),910001),
         (910001,10,922012,2,'fixture',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),910001)""")
    terms={"coupon_type":"direct_discount","discount_amount":"5.00","validity_days":30,
           "applicable_scope":{"business_types":["product"]}}
    snap=json.dumps({"terms":terms,"coupon_name":"At claim","internal_marker":"never-return"})
    template=json.dumps({"terms":terms})
    sql(f"""INSERT INTO coupon_template(coupon_template_id,store_id,coupon_name,terms_json) VALUES
      (922001,910001,'New template name','{template}'),(922002,910001,'Other template','{template}')""")
    def instance(i, source, invite=None, end=None, removed="NULL", customer=910001, ticket_tpl=922001):
        if invite is not None:
            sql(f"""INSERT INTO invite_code(invite_code_id,store_id,invite_code_digest,invite_code_content_type,
                  coupon_template_id,terms_snapshot,created_by_staff_id,created_at,expires_at)
                  VALUES({invite},910001,UNHEX(SHA2('fixture-{invite}',256)),'coupon',{ticket_tpl},'{snap}',910001,
                  {stamp}-INTERVAL 2 HOUR,{stamp}+INTERVAL 70 HOUR)""")
        sql(f"""INSERT INTO coupon_instance(coupon_instance_id,store_id,customer_id,coupon_template_id,source_invite_code_id,
               coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until,removed_at)
               VALUES({i},910001,{customer},922001,{invite or 'NULL'},'{source}','coupon','{snap}',{stamp},
               {end or stamp+" + INTERVAL 2 DAY"},{removed})""")
    instance(9,"invite_code",922039)
    instance(10,"invite_code",922040)
    instance(11,"invite_code",922041,removed="UTC_TIMESTAMP(3)")
    instance(12,"invite_code",922042,end=stamp+" + INTERVAL 1 HOUR")
    instance(13,"invite_code",922043)
    instance(14,"manual_grant")
    instance(15,"invite_code",922045,customer=922003)
    instance(16,"invite_code",922046,ticket_tpl=922002)
    instance(MAX,"invite_code",922047)
    sql("""INSERT INTO coupon_settlement_lock(store_id,coupon_instance_id,customer_id,entitlement_kind,order_id,
           settlement_id,lock_token,locked_at,lock_expires_at)
           VALUES(910001,13,910001,'coupon',9,922013,UNHEX(REPEAT('12',16)),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 1 HOUR);
           INSERT INTO coupon_redemption(store_id,coupon_instance_id,customer_id,order_id,settlement_id,entitlement_kind,
           calculation_snapshot,coupon_redeemed_at) VALUES(910001,10,910001,10,922011,'coupon',JSON_OBJECT(),UTC_TIMESTAMP(3));""")
    # Explicit true zero and a non-invite gift must not become additional consumption lines.
    sql(f"""INSERT INTO order_settlement(settlement_id,store_id,order_id,settlement_scope,settlement_status,
        original_receivable_amount,final_receivable_amount,settled_at,waiver_reason,created_at)
        VALUES(922014,910001,101,'whole_order','waived',20,0,UTC_TIMESTAMP(3),'fixture',{stamp});
        INSERT INTO wallet_account(wallet_account_id,store_id,customer_id) VALUES(922051,910001,910001);
        INSERT INTO wallet_recharge(recharge_id,store_id,wallet_account_id,recharge_paid_amount,recharge_bonus_amount,
          payment_method,gift_note,occurred_at,created_at,staff_id) VALUES(922052,910001,922051,20,0,'cash',
          'coupon gift fixture',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),910001);
        INSERT INTO coupon_instance(coupon_instance_id,store_id,customer_id,coupon_template_id,source_recharge_id,
          source_wallet_id,coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until)
          VALUES(17,910001,910001,922001,922052,922051,'recharge_gift','coupon','{snap}',{stamp},{stamp}+INTERVAL 2 DAY)""")
    def facts():
        tables=("consumption_order","order_settlement","payment_record","refund_record","coupon_instance",
                "coupon_redemption","coupon_settlement_lock","inventory_movement","inventory_reservation","wallet_ledger",
                "outbox_event","audit_log","idempotency_record")
        q=[f"(SELECT COUNT(*) FROM {t})" for t in tables]
        q+=["(SELECT SUM(total_payment_amount) FROM payment_record)","(SELECT SUM(refund_requested_amount) FROM refund_record)"]
        return sql("SELECT "+",".join(q))
    before=facts()
    old=legacy("listOwnOrders","/orders?limit=50")
    old_coupons=legacy("listOwnCoupons","/coupons?limit=50")
    first=hist("limit=50")
    assert first["next_cursor"] and len(first["items"])==50
    second=hist("limit=50&"+urlencode({"cursor":first["next_cursor"]}))
    assert second["next_cursor"] is None
    limit5=hist("limit=5")
    assert len(limit5["items"])==5 and limit5["next_cursor"] is not None and limit5==hist("limit=05")
    print("PASS limit=05 equals limit=5 (same five items and next cursor)",flush=True)
    items=first["items"]+second["items"]
    assert len({*keys(first),*keys(second)})==len(items)==60
    assert keys(first)[:10] == [("order",str(MAX)),("order",str(MAX-1)),("order","10"),("order","9"),
        ("invite_claim",str(MAX)),("invite_claim","13"),("invite_claim","12"),("invite_claim","11"),
        ("invite_claim","10"),("invite_claim","9")]
    claim={r["coupon_instance_id"]:r for r in items if r["history_type"]=="invite_claim"}
    assert {k:r["coupon_status"] for k,r in claim.items()} == {str(MAX):"available","9":"available","10":"used",
                                                           "11":"removed","12":"expired","13":"locked"}
    assert claim["10"]["order_id"]=="10" and claim["10"]["coupon_redeemed_at"]
    assert all(r["order_id"] is None and r["coupon_redeemed_at"] is None for k,r in claim.items() if k!="10")
    assert claim["9"]["terms"]==terms and claim["9"]["coupon_name"]=="At claim"
    assert "never-return" not in json.dumps(items)
    order10=next(r["order"] for r in items if r["history_type"]=="order" and r["order"]["order_id"]=="10")
    assert [order10[k] for k in ("original_receivable_amount","final_receivable_amount","paid_amount","refund_amount")] == [
            "95.00","80.00","80.00","5.00"]
    assert order10 == next(r for r in old["items"] if r["order_id"]=="10")==legacy("getOwnOrder","/orders/10")["order"]
    order9=next(r["order"] for r in items if r["history_type"]=="order" and r["order"]["order_id"]=="9")
    assert order9["original_receivable_amount"] is None and order9["final_receivable_amount"] is None
    assert legacy("listOwnOrders","/orders?limit=50")==old and legacy("listOwnCoupons","/coupons?limit=50")==old_coupons
    waived=next(r["order"] for r in items if r["history_type"]=="order" and r["order"]["order_id"]=="101")
    assert (waived["final_receivable_amount"],waived["paid_amount"],waived["payment_status"])==("0.00","0.00","waived")
    assert "17" not in claim
    assert facts()==before
    print("PASS real same-time rank + 9/10 + UINT64_MAX, 60 unique rows, unmultiplied gross/refund, saved terms/states, legacy equality and no writes",flush=True)
    walk=[]; token=None
    for _ in range(len(items)):
        pg=hist("limit=1"+("&"+urlencode({"cursor":token}) if token else ""))
        walk.extend(keys(pg)); token=pg["next_cursor"]
    assert token is None and walk==keys(first)+keys(second)
    assert all(r["history_type"]=="order" and r["order"]["order_type"]=="product" for r in hist("order_type=product")["items"])
    one=hist("limit=1"); token=one["next_cursor"]
    def cur(t): return urlencode({"cursor":t})
    bad(cur(token)+"&order_type=product"); bad(cur(old["next_cursor"]))
    bad(cur(legacy("listOwnCoupons","/coupons?limit=1")["next_cursor"]))
    bad(cur(token),store="922001"); bad(cur(token),actor=fresh)
    fresh_keys=keys(hist(actor=fresh))
    assert fresh_keys==[("order","922021"),("invite_claim","15")]
    order(155,"wash_groom","UTC_TIMESTAMP(3)")
    assert keys(hist("limit=1&"+cur(token)))==[("order",str(MAX-1))]
    assert keys(hist("limit=1"))==[("order","155")]
    # A later confirmed refund changes only the amount/status, not the original creation/claim or its gross.
    sql("""INSERT INTO refund_record(store_id,order_id,settlement_id,refund_requested_amount,refund_reason,
           refunded_at,refund_recorded_at,refund_recorded_by_staff_id)
           VALUES(910001,10,922011,1,'second fixture',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),910001)""")
    refreshed=hist("limit=50")
    changed=next(r["order"] for r in refreshed["items"] if r["history_type"]=="order" and r["order"]["order_id"]=="10")
    assert changed["refund_amount"]=="6.00" and changed["paid_amount"]=="80.00" and changed["created_at"]==order10["created_at"]
    assert [r for r in refreshed["items"] if r["history_type"]=="invite_claim" and r["coupon_instance_id"]=="10"]==[claim["10"]]
    # The frozen schema permits only one redemption row per instance. A non-final settlement cannot
    # back an effective redeemed link; never invent a reversal table or disable referential checks.
    assert sql("SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema=DATABASE() AND table_name='coupon_redemption' AND index_name='PRIMARY' AND column_name='coupon_instance_id' AND non_unique=0")=="1"
    sql("""INSERT INTO coupon_redemption(store_id,coupon_instance_id,customer_id,order_id,settlement_id,entitlement_kind,
           calculation_snapshot,coupon_redeemed_at) VALUES(910001,9,910001,9,922013,'coupon',JSON_OBJECT(),UTC_TIMESTAMP(3))""")
    stale=next(r for r in hist("limit=50")["items"] if r["history_type"]=="invite_claim" and r["coupon_instance_id"]=="9")
    assert stale["order_id"] is None and stale["coupon_redeemed_at"] is None and stale["coupon_status"]!="used"
    # Preserve the existing /coupons behavior for a synthetic historical inconsistency.
    assert {c["coupon_instance_id"]:c["coupon_status"] for c in legacy("listOwnCoupons","/coupons?limit=50")["items"]}["9"]=="used"
    print("PASS non-terminal history link withheld; legacy coupon status remains unchanged",flush=True)
    # A required instance snapshot cannot be replaced with today's template or an empty successful response.
    sql("UPDATE coupon_instance SET terms_snapshot=JSON_OBJECT('coupon_name','broken synthetic fixture') WHERE coupon_instance_id=9")
    err("limit=50",503,"DEPENDENCY_UNAVAILABLE")
    sql(f"UPDATE coupon_instance SET terms_snapshot='{snap}' WHERE coupon_instance_id=9")
    print("PASS zero waiver, excluded manual/recharge/unmatched facts, original gross after refund, ineffective redemption and real 503",flush=True)
    # Re-authorize on every request. The previous binding cannot keep a list or its detail readable.
    fresh_cursor=hist("limit=1",actor=fresh)["next_cursor"]
    assert fresh_cursor
    sql("UPDATE store_customer SET platform_user_id=NULL,binding_state='unbound',customer_contact_mobile=NULL WHERE customer_id=922003")
    assert hist(actor=fresh)=={"items":[],"next_cursor":None}; bad(cur(fresh_cursor),actor=fresh)
    send("getOwnOrder","GET",BASE+"/orders/922021",**fresh,want=404,error="NOT_FOUND")
    print("PASS 60 one-item pages, scoped/legacy cursor rejection, new insertion, lost binding and original-order reauthorization",flush=True)


if __name__=="__main__":
    main(exercise,client_probe=None)
