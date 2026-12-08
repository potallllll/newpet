"""M3.2-B isolated MySQL/HTTP coupon lifecycle and recharge gift integration."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from verify_k2 import http_client, main
from verify_m3_1_b import eventually, race

S, GUEST, TARGET, ROLLBACK, FOREIGN = "910001", "910001", "921201", "921202", "921210"
TEMPLATES = "/staff/coupon-templates"
OWNER_TEMPLATES = "/owner/coupon-templates"
OWN = f"/customer/stores/{S}/coupons"
MISSING = "999999999"
REQUIRED = {
    "createCouponTemplate", "updateCouponTemplate", "listGrantableTemplates",
    "grantCustomerCoupons", "removeUnusedCoupons", "listStaffCustomerCoupons", "listOwnCoupons",
    "recordRecharge",
}

def exercise(endpoint, sql, start):
    seen = set()
    send = http_client(endpoint, seen)

    def login(name, audience):
        p = send("exchangeWeChat", "POST", "/auth/wechat/exchange", audience=audience,
                 body={"wx_login_code": "local-"+name})
        if p["state"] == "mobile_required":
            p = send("verifyWeChatPhone", "POST", "/auth/wechat/phone", audience=audience,
                     token=p["challenge_token"], body={"wx_phone_code": "local-"+name+"-phone"})
        assert p["state"] == "authenticated", p
        return dict(audience=audience, token=p["access_token"])

    owner, guest, new = login("owner", "staff"), login("customer", "customer"), login("new", "customer")
    def request(op, verb, path, actor, **kw):
        return send(op, verb, path, **actor, **kw)
    def get(op, path, actor, **kw):
        return request(op, "GET", path, actor, **kw)
    def post(op, path, actor, key, data, **kw):
        return request(op, "POST", path, actor, key="m32b-"+key, body=data, **kw)
    def get_user(who):
        uid=get("getSessionContext", "/auth/session", who)["platform_user_id"]
        assert uid.isdecimal()
        return uid

    ordinary = login("join", "staff")
    ordinary_id, customer_uid = get_user(ordinary), get_user(new)
    assert customer_uid != get_user(guest)
    sql(f"""INSERT INTO staff(staff_id,store_id,platform_user_id,staff_role,staff_status,staff_display_name,created_at)
VALUES(921201,{S},{ordinary_id},'store_staff','active','Coupon fixture staff',UTC_TIMESTAMP(3));
INSERT INTO active_staff_membership(platform_user_id,store_id,staff_id,staff_role)
VALUES({ordinary_id},{S},921201,'store_staff');
INSERT INTO store_customer(customer_id,store_id,platform_user_id,customer_name,binding_state,created_at)
VALUES({TARGET},{S},{customer_uid},'Coupon gift customer','bound',UTC_TIMESTAMP(3));
INSERT INTO store_customer(customer_id,store_id,customer_name,binding_state,created_at)
VALUES({ROLLBACK},{S},'Coupon rollback case','unbound',UTC_TIMESTAMP(3));
INSERT INTO store(store_id,merchant_id,store_name,store_address,registered_mobile,store_business_hours,
 store_temporary_closures,store_profile_activated_at,created_at)
SELECT {FOREIGN},{FOREIGN},'Other coupon shop','Isolated fixture','+8619900000077',store_business_hours,
 JSON_ARRAY(),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3) FROM store WHERE store_id={S};
INSERT INTO store_customer(customer_id,store_id,customer_name,binding_state,created_at)
VALUES({FOREIGN},{FOREIGN},'Foreign coupon customer','unbound',UTC_TIMESTAMP(3))""")
    ordinary = login("join", "staff")
    assert get("getSessionContext", "/auth/session", ordinary)["staff_context"]["role_key"]=="store_staff"

    all_tables=("wallet_account","wallet_recharge","wallet_ledger","wallet_bonus_allocation","coupon_instance",
                "coupon_template","audit_log","outbox_event","idempotency_record")
    def counts():
        return tuple(sql("SELECT "+",".join(f"(SELECT COUNT(*) FROM {t})" for t in all_tables)).split("\t"))
    def no_effect(call):
        old=counts()
        reply=call()
        assert counts()==old,(old,counts())
        return reply
    def terms(kind="direct_discount", **overrides):
        result={"coupon_type":kind,"applicable_scope":{"business_types":["wash"]},"validity_days":14}
        if kind=="percentage_discount":
            result["discount_rate"]="0.9000"
        else:
            result["discount_amount"]="5.00"
            if kind=="full_reduction": result["minimum_spend"]="30.00"
        return dict(result,**overrides)
    def payload(name="Fixture coupon",kind="direct_discount",note="Template only", **overrides):
        return {"coupon_name":name,"terms":terms(kind,**overrides),"coupon_note":note}
    def template(key,name="Fixture coupon",kind="direct_discount",**kw):
        return post("createCouponTemplate",OWNER_TEMPLATES,owner,key,payload(name,kind,**kw),want=201)
    def change(key,template_,*,enabled,**updates):
        args={k:template_[k] for k in ("coupon_name","row_version","terms")}
        args.update(coupon_enabled=enabled,**updates)
        return request("updateCouponTemplate","PUT",OWNER_TEMPLATES+"/"+template_["coupon_template_id"],owner,
                       key="m32b-"+key,body=args)
    def templates(actor=owner,**query):
        return get("listGrantableTemplates",TEMPLATES+("?"+urlencode(query) if query else ""),actor)
    def staff_coupons(c,actor=owner,**q):
        return get("listStaffCustomerCoupons",f"/staff/customers/{c}/coupons"+
                   (("?"+urlencode(q)) if q else ""),actor)["items"]
    def grantline(t,n=1):
        return {"coupon_template_id":t["coupon_template_id"],"coupon_grant_quantity":n}
    def grants(key,c,items,actor=owner,**kw):
        expected=kw.pop("want",201)
        return post("grantCustomerCoupons",f"/staff/customers/{c}/coupons/grants",actor,key,
                    {"items":items,"audit_reason":None},want=expected,**kw)
    def remove(key,c,ids,actor=owner,**kw):
        return post("removeUnusedCoupons",f"/staff/customers/{c}/coupons/removals",actor,key,
                    {"coupon_instance_ids":ids,"audit_reason":None},**kw)

    for tag, args in [
        ("zero-full",payload(kind="full_reduction",minimum_spend="0.00")),
        ("zero-rate",payload(kind="percentage_discount",discount_rate="0.0000")),
        ("one-rate",payload(kind="percentage_discount",discount_rate="1.0000")),
        ("rate-lf",payload(kind="percentage_discount",discount_rate="0.1\n")),
        ("rate-crlf",payload(kind="percentage_discount",discount_rate="0.1\r\n")),
        ("full-extra",payload(kind="full_reduction",discount_rate="0.8")),
        ("business-dup",payload(applicable_scope={"business_types":["wash","wash"]})),
    ]:
        no_effect(lambda:post("createCouponTemplate",OWNER_TEMPLATES,owner,tag,args,want=400,error="INVALID_REQUEST"))
    no_effect(lambda:post("createCouponTemplate",OWNER_TEMPLATES,ordinary,"staff-create",payload(),
                          want=403,error="ACTION_FORBIDDEN"))
    direct=template("direct","Gift direct")
    full=template("full","Full reduction","full_reduction",note=None)
    percent=template("percent","Discount","percentage_discount")
    for value in ("0.1","0.0001"):
        row=template("valid-"+value,"Strict valid "+value,"percentage_discount",discount_rate=value)
        assert row["terms"]["discount_rate"]==value
    assert direct["coupon_enabled"] and direct["coupon_note"]=="Template only"
    assert "coupon_note" not in direct["terms"]
    assert template("direct","Gift direct")==direct
    disabled=change("disable",percent,enabled=False)
    assert not disabled["coupon_enabled"]
    assert percent["coupon_template_id"] not in {t["coupon_template_id"] for t in templates(ordinary)["items"]}
    get("listGrantableTemplates",TEMPLATES+"?template_state=disabled",ordinary,want=403,error="ACTION_FORBIDDEN")
    get("listGrantableTemplates",TEMPLATES+"?template_state=all",ordinary,want=403,error="ACTION_FORBIDDEN")
    assert disabled["coupon_template_id"] in {t["coupon_template_id"] for t in templates(template_state="disabled")["items"]}
    first=templates(limit=1,template_state="all")
    assert first["next_cursor"]
    t2=templates(limit=1,template_state="all",cursor=first["next_cursor"])
    assert [x["coupon_template_id"] for x in first["items"]]!=[x["coupon_template_id"] for x in t2["items"]]
    get("listGrantableTemplates",TEMPLATES+"?"+urlencode({"template_state":"active","cursor":first["next_cursor"]}),
        ordinary,want=400,error="INVALID_REQUEST")
    print("PASS three coupon template types, exact regex, privacy, role/scoped template cursors and idempotent creation",flush=True)

    before_out=sql("SELECT COUNT(*) FROM outbox_event")
    manual=grants("manual",TARGET,[grantline(direct,2),grantline(full)],ordinary)
    ids=manual["coupon_instance_ids"];assert len(ids)==len(set(ids))==3
    assert grants("manual",TARGET,[grantline(direct,2),grantline(full)],ordinary)==manual
    original_grant_url=f"/staff/customers/{TARGET}/coupons/grants"
    for absent in ({},{"audit_reason":""},{"audit_reason":"  "}):
        assert post("grantCustomerCoupons",original_grant_url,ordinary,"manual",
                    {"items":[grantline(direct,2),grantline(full)],**absent},want=201)==manual
    no_effect(lambda:grants("manual-duplicate",TARGET,[grantline(direct),grantline(direct)],ordinary,
                            want=400,error="INVALID_REQUEST"))
    no_effect(lambda:grants("mixed-disabled",TARGET,[grantline(direct),grantline(disabled)],ordinary,
                            want=409,error="STATE_CONFLICT"))
    assert sql(f"""SELECT COUNT(*) FROM coupon_instance WHERE store_id={S} AND customer_id={TARGET}
 AND coupon_source_type='manual_grant' AND source_recharge_id IS NULL AND source_wallet_id IS NULL""")=="3"
    original=staff_coupons(TARGET,ordinary)
    assert len(original)==3 and all("coupon_note" not in c and "coupon_note" not in c["terms"] for c in original)
    direct_v2=change("edit",direct,enabled=True,coupon_name="Gift direct changed",coupon_note=None)
    assert direct_v2["coupon_name"]!="Gift direct" and staff_coupons(TARGET,ordinary)==original
    new_rows=get("listOwnCoupons",OWN,new)["items"]
    assert {c["coupon_instance_id"] for c in new_rows}==set(ids)
    assert not get("listOwnCoupons",OWN,guest)["items"]
    get("listStaffCustomerCoupons",f"/staff/customers/{FOREIGN}/coupons",ordinary,want=404,error="NOT_FOUND")
    other_id=grants("other-customer",ROLLBACK,[grantline(full)],ordinary)["coupon_instance_ids"][0]
    no_effect(lambda:remove("wrong-customer-batch",TARGET,[ids[0],other_id],ordinary,want=404,error="NOT_FOUND"))
    one=remove("remove",TARGET,[ids[0]],ordinary)
    assert remove("remove",TARGET,[ids[0]],ordinary)==one
    assert {c["coupon_instance_id"]:c["coupon_status"] for c in staff_coupons(TARGET,ordinary)}[ids[0]]=="removed"
    no_effect(lambda:remove("contains-removed",TARGET,ids,ordinary,want=409,error="STATE_CONFLICT"))
    no_effect(lambda:grants("grant-limit",TARGET,[grantline(direct,201)],ordinary,
                            want=422,error="BUSINESS_RULE_VIOLATION"))
    # Current lock and redemption are controlled SQL test fixtures: neither C's
    # settlement APIs nor any real payment are exercised by the B coupon admin.
    locked=ids[1]
    expired=grants("expire-case",TARGET,[grantline(full)],ordinary)["coupon_instance_ids"][0]
    used=grants("used-case",TARGET,[grantline(full)],ordinary)["coupon_instance_ids"][0]
    sql(f"""INSERT INTO consumption_order(order_id,store_id,customer_id,order_type,order_status,source_channel,
 occurred_at,created_at) VALUES(921221,{S},{TARGET},'wash_groom','open','staff',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3));
 INSERT INTO order_settlement(settlement_id,store_id,order_id,settlement_scope,settlement_status,
 original_receivable_amount,final_receivable_amount,created_at)
 VALUES(921221,{S},921221,'whole_order','pending',30.00,30.00,UTC_TIMESTAMP(3));
 INSERT INTO coupon_settlement_lock(store_id,coupon_instance_id,customer_id,entitlement_kind,order_id,
 settlement_id,lock_token,locked_at,lock_expires_at)
 VALUES({S},{locked},{TARGET},'coupon',921221,921221,UNHEX('AABBCCDDEEFF00112233445566778899'),
        UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 10 MINUTE);
 INSERT INTO coupon_redemption(store_id,coupon_instance_id,customer_id,order_id,settlement_id,entitlement_kind,
 calculation_snapshot,coupon_redeemed_at)
 VALUES({S},{used},{TARGET},921221,921221,'coupon',JSON_OBJECT(),UTC_TIMESTAMP(3));
 UPDATE coupon_instance SET valid_from=UTC_TIMESTAMP(3)-INTERVAL 2 DAY,
      valid_until=UTC_TIMESTAMP(3)-INTERVAL 1 DAY WHERE coupon_instance_id={expired}""")
    status={c["coupon_instance_id"]:c["coupon_status"] for c in staff_coupons(TARGET,ordinary)}
    assert (status[locked],status[used],status[expired])==("locked","used","expired")
    for code,coupon in (("locked",locked),("used",used),("expired",expired)):
        no_effect(lambda:remove("mixed-"+code,TARGET,[ids[2],coupon],ordinary,want=409,error="STATE_CONFLICT"))
    assert sql(f"SELECT removed_at IS NULL FROM coupon_instance WHERE coupon_instance_id={ids[2]}")=="1"
    edited,raced=race(lambda:change("race-template-edit",full,enabled=True,
                                       coupon_name="Full newer",terms=terms("full_reduction",discount_amount="8.00")),
                        lambda:grants("race-template-grant",ROLLBACK,[grantline(full)],ordinary))
    assert edited["coupon_name"]=="Full newer"
    picked=next(c for c in staff_coupons(ROLLBACK,ordinary) if c["coupon_instance_id"]==raced["coupon_instance_ids"][0])
    assert (picked["coupon_name"],picked["terms"]["discount_amount"]) in {("Full reduction","5.00"),("Full newer","8.00")}
    assert sql("SELECT COUNT(*) FROM outbox_event")==before_out
    print("PASS real grants/removal, old terms snapshot, same-key replay, tenant/history isolation and no manual events",flush=True)

    def gift(t, q=1): return [grantline(t,q)]
    now=(datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat(timespec="seconds")
    def body(t=direct_v2,q=2):
        return dict(row_version=None,recharge_paid_amount="63.00",recharge_bonus_amount="7.00",
                    recharge_bonus_coupon_items=gift(t,q),payment_method="cash",occurred_at=now,
                    wallet_note="Isolated gift acceptance note")
    def recharge(key,c=TARGET,data=None,actor=None,**kw):
        status=kw.pop("want",201)
        return post("recordRecharge",f"/staff/customers/{c}/recharges",actor or ordinary,key,
                    body() if data is None else data,want=status,**kw)
    closed=no_effect(lambda:recharge("closed",want=503,error="DEPENDENCY_UNAVAILABLE"))
    assert closed["detail"]=="RECHARGE_RECORDING_NOT_OPEN"
    start(overrides={"NEWPET_WALLET_LOCAL_RECHARGE_ENABLED":"true"})
    owner,guest,new,ordinary=login("owner","staff"),login("customer","customer"),login("new","customer"),login("join","staff")
    bad=body();bad["recharge_bonus_coupon_items"]=[grantline(direct_v2),{"coupon_template_id":MISSING,"coupon_grant_quantity":1}]
    no_effect(lambda:recharge("gift-missing",ROLLBACK,bad,want=404,error="NOT_FOUND"))
    no_effect(lambda:recharge("gift-disabled",ROLLBACK,body(disabled),want=409,error="STATE_CONFLICT"))
    no_effect(lambda:recharge("gift-foreign",FOREIGN,want=404,error="NOT_FOUND"))
    sql("""CREATE TRIGGER fail_b_gift BEFORE INSERT ON outbox_event FOR EACH ROW
 SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='isolated B whole transaction rollback probe'""",admin=True)
    try:
        no_effect(lambda:recharge("gift-rollback",ROLLBACK,want=500,error="INTERNAL_ERROR"))
    finally:
        sql("DROP TRIGGER fail_b_gift",admin=True)
    assert sql(f"SELECT COUNT(*) FROM wallet_account WHERE store_id={S} AND customer_id={ROLLBACK}")=="0"
    reopened=recharge("gift-rollback",ROLLBACK)
    assert sql(f"SELECT COUNT(*) FROM coupon_instance WHERE source_recharge_id={reopened['recharge_id']}")=="2"
    a,b=race(lambda:recharge("gift-real"), lambda:recharge("gift-real"))
    assert a==b
    rid=a["recharge_id"];assert rid.isdecimal()
    assert recharge("gift-real")==a
    assert len(a["recharge_bonus_coupon_items"])==1 and a["recharge_bonus_coupon_items"][0]["coupon_grant_quantity"]==2
    differing=body(q=3)
    no_effect(lambda:recharge("gift-real",data=differing,want=409,error="IDEMPOTENCY_CONFLICT"))
    statement=sql(f"""SELECT CONCAT_WS(',', w.principal_balance,w.bonus_balance,w.row_version,
 (SELECT COUNT(*) FROM wallet_recharge r WHERE r.store_id=w.store_id AND r.wallet_account_id=w.wallet_account_id),
 (SELECT COUNT(*) FROM wallet_ledger l WHERE l.store_id=w.store_id AND l.wallet_account_id=w.wallet_account_id
      AND l.event_kind='recharge' AND l.fact_id={rid} AND l.principal_delta=63.00 AND l.bonus_delta=7.00),
 (SELECT SUM(delta_amount) FROM wallet_bonus_allocation b WHERE b.store_id=w.store_id AND b.wallet_account_id=w.wallet_account_id AND b.recharge_id={rid}),
 (SELECT COUNT(*) FROM coupon_instance i WHERE i.store_id=w.store_id AND i.customer_id=w.customer_id
      AND i.source_wallet_id=w.wallet_account_id AND i.source_recharge_id={rid}
      AND i.coupon_source_type='recharge_gift' AND i.coupon_template_id={direct_v2['coupon_template_id']}))
 FROM wallet_account w WHERE w.store_id={S} AND w.customer_id={TARGET}""")
    assert statement=="63.00,7.00,1,1,1,7.00,2",statement
    notices=eventually(lambda:get("listOwnMessages",f"/messages?store_id={S}",new)["items"],
                       lambda rows:any("赠券 2 张" in (m.get("message_summary") or "") for m in rows),
                       "original gift notice appears")
    notice=[m for m in notices if "赠券 2 张" in (m.get("message_summary") or "")]
    assert len(notice)==1 and notice[0]["jump_target"] is None
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE event_type='wallet.recharged' AND subject_id='{rid}'")=="1"
    giftid=sql(f"SELECT MIN(coupon_instance_id) FROM coupon_instance WHERE source_recharge_id={rid}")
    remove("gift-remove",TARGET,[giftid],ordinary)
    assert recharge("gift-real")==a
    later=get("listOwnMessages",f"/messages?store_id={S}",new)["items"]
    assert next(m for m in later if m["message_id"]==notice[0]["message_id"])["message_summary"]==notice[0]["message_summary"]
    assert REQUIRED<=seen, REQUIRED-seen
    print("PASS B all 7 coupon APIs plus recharge gift: atomic MySQL reconciliation, rollback, one receipt/ledger/outbox, immutable sourced gifts and message",flush=True)

if __name__=="__main__":
    main(exercise,client_probe="verify_m3_2_b_clients.cjs",server_control=True)
