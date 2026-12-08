"""M3.2-A: real local HTTP, MySQL ledger, Redis and miniapp component workflow."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from urllib.parse import urlencode

from verify_k2 import http_client, main
from verify_m3_1_b import choice, eventually, race

S="910001"
W="/customer/stores/"+S+"/wallet"
L="/staff/recharges"
KEY="wallet-acceptance-"
Z=timezone(timedelta(hours=8))

def test(base, sql, start):
    seen=set()
    api=http_client(base,seen)
    def login(name,role):
        a=api("exchangeWeChat","POST","/auth/wechat/exchange",audience=role,body={"wx_login_code":"local-"+name})
        if a["state"]=="mobile_required":
            a=api("verifyWeChatPhone","POST","/auth/wechat/phone",audience=role,token=a["challenge_token"],
                  body={"wx_phone_code":"local-"+name+"-phone"})
        assert a["state"]=="authenticated",a
        return dict(audience=role,token=a["access_token"])
    owner=login("owner","staff")
    guest=login("customer","customer")
    def GET(op,path,who,**kw): return api(op,"GET",path,**who,**kw)
    def SW(c=S): return GET("getStaffWallet",f"/staff/customers/{c}/wallet",owner)
    def CW(who=None): return GET("getOwnWallet",W,who or guest)
    def CL(part="",who=None): return GET("listOwnWalletLedger",W+"/ledger"+part,who or guest)
    def list_(**q): return GET("listRecharges",L+"?"+urlencode(q),owner)
    yesterday=(datetime.now(Z)-timedelta(days=1)).replace(hour=11,minute=5,second=0,microsecond=0)
    today=datetime.now(Z).date().isoformat()
    def body(p="300.00",v=None,**kw):
        return dict(row_version=v,recharge_paid_amount=p,payment_method="cash",occurred_at=yesterday.isoformat(),**kw)
    def put(k, data, c=S, w=201, err=None, who=None):
        return api("recordRecharge","POST",f"/staff/customers/{c}/recharges",**(who or owner),
                   body=data,key=KEY+k,want=w,error=err)
    def balance(c): return sql(f"SELECT CONCAT_WS(',',principal_balance,bonus_balance,row_version) FROM wallet_account WHERE store_id={S} AND customer_id={c}")
    def count(table): return sql(f"SELECT COUNT(*) FROM {table}")
    def check(c):
        ws=sql(f"SELECT wallet_account_id FROM wallet_account WHERE store_id={S} AND customer_id={c}")
        rows=sql(f"""SELECT CONCAT_WS(',',principal_before,bonus_before,principal_delta,bonus_delta,
 principal_after,bonus_after,fact_id,balance_ledger_id) FROM wallet_ledger
 WHERE store_id={S} AND wallet_account_id={ws} ORDER BY balance_ledger_id ASC""").splitlines()
        old=(Decimal(0),Decimal(0))
        sum_p=sum_b=Decimal(0)
        for row in rows:
            p,b,dp,db,ap,ab=map(Decimal,row.split(",")[:6])
            rid,lid=row.split(",")[-2:]
            assert (p,b)==old and (ap,ab)==(p+dp,b+db)
            assert sql(f"""SELECT COUNT(*) FROM wallet_recharge r JOIN wallet_ledger l ON l.store_id=r.store_id
 AND l.wallet_account_id=r.wallet_account_id AND l.fact_id=r.recharge_id AND l.event_kind='recharge'
 WHERE r.store_id={S} AND r.wallet_account_id={ws} AND l.balance_ledger_id={lid} AND r.recharge_id={rid}
 AND r.recharge_paid_amount=l.principal_delta AND r.recharge_bonus_amount=l.bonus_delta""")=="1"
            alloc=sql(f"""SELECT CONCAT_WS(',',recharge_id,delta_amount) FROM wallet_bonus_allocation
 WHERE store_id={S} AND wallet_account_id={ws} AND balance_ledger_id={lid}""")
            assert alloc==(f"{rid},{db:.2f}" if db>0 else "")
            sum_p+=dp;sum_b+=db;old=(ap,ab)
        assert len(rows)==int(sql(f"SELECT COUNT(*) FROM wallet_recharge WHERE store_id={S} AND wallet_account_id={ws}"))
        assert old==tuple(map(Decimal,balance(c).split(",")[:2]))==(sum_p,sum_b)
        alloc=Decimal(sql(f"SELECT COALESCE(SUM(delta_amount),0) FROM wallet_bonus_allocation WHERE store_id={S} AND wallet_account_id={ws}"))
        assert alloc==sum_b
        view=SW(c)
        assert Decimal(view["available_balance"])==sum_p+sum_b

    assert SW()["row_version"] is None and CW()["available_balance"]=="0.00" and CL()["items"]==[]
    assert count("wallet_account")=="0"
    sql("""INSERT INTO store(store_id,merchant_id,store_name,store_address,registered_mobile,store_business_hours,
 store_temporary_closures,store_profile_activated_at,created_at)
 SELECT 921010,921010,'Other wallet shop','Isolated fixture','+8619900000017',store_business_hours,
  JSON_ARRAY(),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3) FROM store WHERE store_id=910001;
 INSERT INTO store_customer(customer_id,store_id,customer_name,binding_state,created_at)
 VALUES(921010,921010,'Foreign customer','unbound',UTC_TIMESTAMP(3));
 INSERT INTO wallet_account(store_id,customer_id,principal_balance) VALUES(921010,921010,88.00)""")
    gift=[{"coupon_template_id":"910001","coupon_grant_quantity":1}]
    blank_without_gift=body(wallet_note="   ")
    gift_without_note=body(recharge_bonus_coupon_items=gift)
    gift_request=body(recharge_bonus_coupon_items=gift,wallet_note="gift gate probe")
    missing="999999999"
    gated="RECHARGE_RECORDING_NOT_OPEN"

    def rejection_snapshot():
        # Compare business facts only: sessions may legitimately renew, and the Outbox
        # worker is allowed to advance delivery state for existing rows.
        return sql(f"""SELECT CONCAT_WS(',',store_id,customer_id,wallet_account_id,principal_balance,bonus_balance,row_version)
 FROM wallet_account WHERE store_id IN ({S},921010) ORDER BY store_id,customer_id;
 SELECT
  (SELECT COUNT(*) FROM wallet_recharge WHERE store_id IN ({S},921010)),
  (SELECT COUNT(*) FROM wallet_ledger WHERE store_id IN ({S},921010)),
  (SELECT COUNT(*) FROM wallet_bonus_allocation WHERE store_id IN ({S},921010)),
  (SELECT COUNT(*) FROM coupon_instance WHERE store_id IN ({S},921010)),
  (SELECT COUNT(*) FROM audit_log WHERE store_id IN ({S},921010) AND object_type='wallet_recharge'),
  (SELECT COUNT(*) FROM outbox_event WHERE store_id IN ({S},921010) AND event_type='wallet.recharged');
 SELECT CONCAT_WS(',',idempotency_record_id,scope_id,actor_kind,actor_id,action_key,HEX(idempotency_key),
  HEX(request_hash),record_state,result_object_type,result_object_id,result_code,created_at,completed_at)
 FROM idempotency_record WHERE scope_kind='store' AND scope_id IN ({S},921010)
  AND action_key LIKE 'wallet.recharged.%' ORDER BY idempotency_record_id""")

    def rejected(k,data,c,status,code,detail=None):
        before=rejection_snapshot()
        problem=put(k,data,c=c,w=status,err=code)
        if detail is not None:
            assert problem["detail"]==detail,problem
        assert rejection_snapshot()==before,k
        return {k:v for k,v in problem.items() if k!="request_id"}

    # A closed gate must not swallow input validation or disclose out-of-store IDs.
    for c in (S,"921010",missing):
        rejected("closed-blank-"+c,blank_without_gift,c,400,"INVALID_REQUEST")
    for case,data in (("plain",body()),("note",gift_without_note),("coupons",gift_request)):
        assert rejected("closed-foreign-"+case,data,"921010",404,"NOT_FOUND")==rejected(
            "closed-missing-"+case,data,missing,404,"NOT_FOUND")
    rejected("closed-gift-no-note",gift_without_note,S,422,"REQUIRED_GIFT_NOTE")
    rejected("closed-valid-gift",gift_request,S,503,"DEPENDENCY_UNAVAILABLE",gated)
    rejected("closed-valid",body(),S,503,"DEPENDENCY_UNAVAILABLE",gated)
    print("PASS production-default write gate, scoped errors and read-only empty wallet",flush=True)
    start(overrides={"NEWPET_WALLET_LOCAL_RECHARGE_ENABLED":"true"})
    owner=login("owner","staff");guest=login("customer","customer")
    other=login("new","customer")
    staff_scope=lambda who=owner: api("getSessionContext","GET","/auth/session",**who)
    assert staff_scope()["staff_context"]["store_id"]==S
    balance_inputs=[("zero",body("0.00"),400,"INVALID_REQUEST"),
        ("negative",body("-1.00"),400,"INVALID_REQUEST"),("precision",body("1.001"),400,"INVALID_REQUEST"),
        ("badtime",dict(body(),occurred_at="2026-01-01T01:00:00"),400,"INVALID_REQUEST"),
        ("future",dict(body(),occurred_at="2099-01-01T01:00:00Z"),400,"INVALID_REQUEST"),
        ("nullnote",body(wallet_note=None),400,"INVALID_REQUEST"),("nullbonus",body(recharge_bonus_amount=None),400,"INVALID_REQUEST"),
        ("badchannel",dict(body(),payment_method="wallet"),400,"INVALID_REQUEST"),
        ("omitnote",body(recharge_bonus_amount="30.00"),422,"REQUIRED_GIFT_NOTE"),
        ("blanknote",body(recharge_bonus_amount="30.00",wallet_note=" "),422,"REQUIRED_GIFT_NOTE")]
    for k,b,s,e in balance_inputs: rejected(k,b,S,s,e)
    rejected("gift-no-note",gift_without_note,S,422,"REQUIRED_GIFT_NOTE")
    # Active gift issuance and invalid/disabled templates use dedicated B fixtures.
    for c in (S,"921010",missing):
        rejected("blank-no-gift-"+c,blank_without_gift,c,400,"INVALID_REQUEST")
    for case,data in (("note",gift_without_note),("coupons",gift_request)):
        assert rejected("open-foreign-"+case,data,"921010",404,"NOT_FOUND")==rejected(
            "open-missing-"+case,data,missing,404,"NOT_FOUND")
    print("PASS strict recharge inputs and ownership precedence",flush=True)

    sql("CREATE TRIGGER test_pause_wallet BEFORE INSERT ON outbox_event FOR EACH ROW SET NEW.next_attempt_at=TIMESTAMPADD(HOUR,2,NEW.next_attempt_at)",admin=True)
    first_body=body(recharge_bonus_amount="30.00",wallet_note="TEST INTERNAL NOTE")
    first=put("first",first_body); rid=first["recharge_id"]
    sql("DROP TRIGGER test_pause_wallet",admin=True)
    assert CW()["available_balance"]=="330.00" and SW()["row_version"]=="1"
    check(S)
    second=put("second",body("100.00","1"))
    assert SW()["row_version"]=="2" and CW()["available_balance"]=="430.00"
    assert put("first",first_body)==first
    # The rejected shape also leaves an existing same-key receipt and funded wallet intact.
    rejected("first",blank_without_gift,S,400,"INVALID_REQUEST")
    assert put("first",first_body)==first
    put("first",dict(first_body,recharge_paid_amount="301.00"),w=409,err="IDEMPOTENCY_CONFLICT")
    assert count("consumption_order")=="0" and count("payment_record")=="0"
    check(S)
    assert sql(f"SELECT COUNT(*) FROM in_app_message m JOIN outbox_event e USING(outbox_event_id) WHERE e.subject_id='{rid}' AND e.event_type='wallet.recharged'")=="0"
    sql(f"UPDATE outbox_event SET next_attempt_at=UTC_TIMESTAMP(3) WHERE subject_id='{rid}' AND event_type='wallet.recharged'")
    def messages(who=guest,shop=S):
        return [x for x in GET("listOwnMessages","/messages?store_id="+shop,who)["items"] if x["message_type"]=="wallet.recharged"]
    msgs=eventually(messages,lambda m:len(m)==2,"two messages")
    by_summary={m["message_summary"]:m for m in msgs}
    assert set(by_summary)=={"本次到账 330.00 元，入账后余额 330.00 元","本次到账 100.00 元，入账后余额 430.00 元"}
    assert all(m["jump_target"] is None and m["message_priority"]=="normal" for m in msgs)
    assert "TEST INTERNAL NOTE" not in str(msgs) and not messages(other)
    saved=json.loads(bytes.fromhex(sql(f"""SELECT HEX(m.visible_payload) FROM in_app_message m JOIN outbox_event e USING(outbox_event_id)
 WHERE e.subject_id='{rid}' AND e.event_type='wallet.recharged'""")).decode("utf-8"))
    assert saved["message_summary"]=="本次到账 330.00 元，入账后余额 330.00 元" and saved["jump_target"] is None, ascii(saved)
    first_msg=by_summary["本次到账 330.00 元，入账后余额 330.00 元"]["message_id"]
    def read(who,store=S,**kw): return api("readOwnMessage","POST","/messages/"+first_msg+"/read?store_id="+store,**who,key=KEY+"msg-read",**kw)
    read(other,want=404,error="NOT_FOUND")
    read(guest,"12345678",want=404,error="NOT_FOUND")
    assert read(guest)==read(guest)=={"acknowledged":True}
    sql(f"UPDATE outbox_event SET delivery_state='pending',next_attempt_at=UTC_TIMESTAMP(3) WHERE subject_id='{rid}' AND event_type='wallet.recharged'")
    eventually(lambda:sql(f"SELECT delivery_state FROM outbox_event WHERE subject_id='{rid}' AND event_type='wallet.recharged'"),
               lambda s:s=="delivered","replay lease")
    assert len(messages())==2 and {m["message_summary"] for m in messages()}==set(by_summary)
    print("PASS reconciliation, original snapshot replay, delayed native message and read isolation",flush=True)

    sql("""INSERT INTO store_customer(customer_id,store_id,customer_name,customer_contact_mobile,binding_state,created_at)
 VALUES(921001,910001,'Concurrent case','+8619900000019','unbound',UTC_TIMESTAMP(3)),
       (921002,910001,'Rollback case','+8619900000018','unbound',UTC_TIMESTAMP(3)),
       (921003,910001,'Pending linkage','+8619900000003','unbound',UTC_TIMESTAMP(3))""")
    GET("getOwnWallet",W,other,want=409,error="CUSTOMER_LINK_REQUIRED")
    GET("listOwnWalletLedger",W+"/ledger",other,want=409,error="CUSTOMER_LINK_REQUIRED")
    GET("getStaffWallet","/staff/customers/999999999/wallet",owner,want=404,error="NOT_FOUND")
    version={(409,"VERSION_CONFLICT")}
    wins=race(lambda:choice(lambda:put("race-one",body("12.00"),"921001"),version),
              lambda:choice(lambda:put("race-two",body("13.00"),"921001"),version))
    assert sum(x[0] for x in wins)==1 and SW("921001")["row_version"]=="1"
    third=body("7.00","1")
    pair=race(lambda:put("race-same",third,"921001"),lambda:put("race-same",third,"921001"))
    assert pair[0]==pair[1] and SW("921001")["row_version"]=="2"
    third=body("8.00","2")
    wins=race(lambda:choice(lambda:put("race-old1",third,"921001"),version),
              lambda:choice(lambda:put("race-old2",third,"921001"),version))
    assert sum(x[0] for x in wins)==1 and SW("921001")["row_version"]=="3"
    check("921001")
    sql("CREATE TRIGGER test_fail_wallet BEFORE INSERT ON outbox_event FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='isolated fixture'",admin=True)
    snapshot=[count(x) for x in ("wallet_account","wallet_recharge","wallet_ledger","wallet_bonus_allocation","audit_log","outbox_event","idempotency_record")]
    rollback=body("11.00",recharge_bonus_amount="2.00",wallet_note="test rollback")
    put("rollback",rollback,"921002",w=500,err="INTERNAL_ERROR")
    assert SW("921002")["row_version"] is None
    assert snapshot==[count(x) for x in ("wallet_account","wallet_recharge","wallet_ledger","wallet_bonus_allocation","audit_log","outbox_event","idempotency_record")]
    sql("DROP TRIGGER test_fail_wallet",admin=True)
    assert put("rollback",rollback,"921002")["recharge_bonus_amount"]=="2.00"
    check("921002")
    print("PASS row-lock races, stable same-key retries, late rollback and retry",flush=True)

    assert not list_(customer_id=S,date_from=yesterday.date().isoformat(),date_to=yesterday.date().isoformat())["items"]
    first_page=list_(customer_id=S,customer_mobile="19900000001",date_from=today,date_to=today,limit=1)
    assert len(first_page["items"])==1 and first_page["next_cursor"]
    next_page=list_(customer_id=S,customer_mobile="19900000001",date_from=today,date_to=today,limit=1,cursor=first_page["next_cursor"])
    assert next_page["items"][0]==first and not next_page["next_cursor"]
    assert not list_(customer_id=S,customer_mobile="19900000019",date_from=today)["items"]
    mid=datetime.fromisoformat(today+"T00:00:00+08:00").astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    # Fixture only: drive stable tie and exact Beijing local midnight using disposable data.
    sql(f"UPDATE wallet_recharge SET created_at='{mid}' WHERE recharge_id IN ({rid},{second['recharge_id']})")
    sql(f"UPDATE wallet_ledger SET created_at='{mid}' WHERE store_id={S} AND event_kind='recharge' AND fact_id IN ({rid},{second['recharge_id']})")
    p=list_(customer_id=S,date_from=today,date_to=today,limit=1)
    q=list_(customer_id=S,date_from=today,date_to=today,limit=1,cursor=p["next_cursor"])
    assert [p["items"][0]["recharge_id"],q["items"][0]["recharge_id"]]==[second["recharge_id"],rid]
    day_after=(datetime.fromisoformat(today).date()+timedelta(days=1)).isoformat()
    assert not list_(customer_id=S,date_from=day_after,date_to=day_after)["items"]
    p=CL("?limit=1");q=CL("?limit=1&"+urlencode({"cursor":p["next_cursor"]}))
    assert p["items"][0]["balance_after"]=="430.00" and q["items"][0]["balance_after"]=="330.00"
    assert all(x["order_id"] is None for x in p["items"]+q["items"])
    assert {"getOwnWallet","listOwnWalletLedger","getStaffWallet","listRecharges","recordRecharge"}<=seen
    sql("""INSERT INTO coupon_template(coupon_template_id,store_id,coupon_name,terms_json,coupon_enabled)
VALUES(921001,910001,'Historical issued coupon',JSON_OBJECT(),FALSE);
INSERT INTO coupon_instance(store_id,customer_id,coupon_template_id,coupon_source_type,entitlement_kind,
 terms_snapshot,valid_from,valid_until,removed_at)
VALUES(910001,910001,921001,'manual_grant','coupon',JSON_OBJECT(),
 TIMESTAMPADD(DAY,-1,UTC_TIMESTAMP(3)),TIMESTAMPADD(DAY,1,UTC_TIMESTAMP(3)),NULL),
 (910001,910001,921001,'manual_grant','coupon',JSON_OBJECT(),
 TIMESTAMPADD(DAY,-3,UTC_TIMESTAMP(3)),TIMESTAMPADD(DAY,-1,UTC_TIMESTAMP(3)),NULL),
 (910001,910001,921001,'manual_grant','coupon',JSON_OBJECT(),
 TIMESTAMPADD(DAY,-1,UTC_TIMESTAMP(3)),TIMESTAMPADD(DAY,1,UTC_TIMESTAMP(3)),UTC_TIMESTAMP(3)),
 (910001,921001,921001,'manual_grant','coupon',JSON_OBJECT(),
 TIMESTAMPADD(DAY,-1,UTC_TIMESTAMP(3)),TIMESTAMPADD(DAY,1,UTC_TIMESTAMP(3)),NULL)""")
    assert SW()["available_coupon_count"]==CW()["available_coupon_count"]==1
    GET("getStaffWallet","/staff/customers/921010/wallet",owner,want=404,error="NOT_FOUND")
    GET("listRecharges",L+"?customer_id=921010",owner,want=404,error="NOT_FOUND")
    put("foreign",body(),c="921010",w=404,err="NOT_FOUND")
    assert GET("getOwnWallet","/customer/stores/921010/wallet",guest)["available_balance"]=="0.00"
    assert not messages(guest,"921010")
    sql("UPDATE staff SET staff_status='disabled' WHERE store_id=910001 AND staff_id=910001")
    GET("getStaffWallet","/staff/customers/"+S+"/wallet",owner,want=401,error="SESSION_REVOKED")
    sql("UPDATE staff SET staff_status='active' WHERE store_id=910001 AND staff_id=910001")
    print("PASS HTTP schema 5/5 scoped (recharge is staged), dates, tied cursors and actual coupon counts",flush=True)
    # Seed a distinct effective membership for the supported local-join identity. Use a
    # fresh real staff session and an unbound customer so the Vue and notice fixtures do not move.
    colleague=login("join","staff")
    colleague_user=staff_scope(colleague)["platform_user_id"]
    assert colleague_user.isdigit()
    staff_id="921020"
    target="921020"
    sql(f"""INSERT INTO staff(staff_id,store_id,platform_user_id,staff_role,staff_status,staff_display_name,created_at)
 VALUES({staff_id},{S},{colleague_user},'store_staff','active','Wallet staff fixture',UTC_TIMESTAMP(3));
 INSERT INTO active_staff_membership(platform_user_id,store_id,staff_id,staff_role)
 VALUES({colleague_user},{S},{staff_id},'store_staff');
 INSERT INTO store_customer(customer_id,store_id,customer_name,binding_state,created_at)
 VALUES({target},{S},'Ordinary staff wallet fixture','unbound',UTC_TIMESTAMP(3))""")
    colleague=login("join","staff")
    ctx=staff_scope(colleague)["staff_context"]
    assert (ctx["store_id"],ctx["staff_id"],ctx["role_key"])==(S,staff_id,"store_staff")
    target_wallet=f"/staff/customers/{target}/wallet"
    target_list=L+"?customer_id="+target
    assert GET("getStaffWallet",target_wallet,colleague)["row_version"] is None
    assert not GET("listRecharges",target_list,colleague)["items"]
    booked=put("ordinary-staff",body("6.25"),c=target,who=colleague)
    assert booked["recharge_paid_amount"]=="6.25"
    after=GET("getStaffWallet",target_wallet,colleague)
    assert (after["row_version"],after["available_balance"])==("1","6.25")
    assert GET("listRecharges",target_list,colleague)["items"]==[booked]
    assert sql(f"SELECT staff_id FROM wallet_recharge WHERE store_id={S} AND recharge_id={booked['recharge_id']}")==staff_id
    check(target)
    print("PASS ordinary active store_staff reads and records one recharge without owner approval",flush=True)

if __name__=="__main__":
    main(test,client_probe="verify_m3_2_a_clients.cjs",server_control=True)
