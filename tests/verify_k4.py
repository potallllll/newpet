"""K4/K5 local acceptance on one original order, a real server and a fresh database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from urllib.parse import quote

from verify_k2 import http_client, main


def exercise(base, sql):
    client = http_client(base, set())

    def api(operation, *args, **kwargs):
        def trace(headers):
            print(f"HTTP {operation} {kwargs.get('want', 200)} request={headers['X-Request-ID']}", flush=True)
        return client(operation, *args, inspect_headers=trace, **kwargs)

    def login(role, identity):
        return api("exchangeWeChat", "POST", "/auth/wechat/exchange", audience=role,
                   body={"wx_login_code": "local-" + identity})

    challenge = login("customer", "new")["challenge_token"]
    customer = api("verifyWeChatPhone", "POST", "/auth/wechat/phone", token=challenge,
                   body={"wx_phone_code": "local-new-phone"})["access_token"]
    outsider = login("customer", "customer")["access_token"]
    staff = {"audience": "staff", "token": login("staff", "owner")["access_token"]}
    pet = api("createOwnedPet", "POST", "/customer/pets", token=customer, key="k4-new-pet",
              body={"pet_name":"K4","pet_type":"dog"}, want=201)["pet_id"]
    store = "/customer/stores/910001"
    start = (datetime.now(timezone(timedelta(hours=8))) + timedelta(days=2)).replace(hour=10,minute=30)
    booking = {"requested_start_at":start.isoformat(), "appointment_type":"wash",
               "items":[{"pet_id":pet,"service_item_id":"910001"}]}
    def book(key):
        return api("createAppointment","POST",store+"/appointments",token=customer,key=key,body=booking,want=201)["appointment_id"]
    def convert(appt, tag):
        path = "/staff/appointments/"+appt
        api("confirmAppointment","POST",path+"/confirm",**staff,key=tag+"-confirm",body={"appointment_version":"1"})
        return api("convertAppointment","POST",path+"/convert",**staff,key=tag+"-convert",
                   body={"appointment_version":"2"},want=201)
    appt = book("k4-original")
    assert appt == book("k4-original")
    assert any(a["appointment_id"]==appt for a in api("listStaffAppointments","GET","/staff/appointments",**staff)["items"])
    receipt = convert(appt,"k4-first")
    order = receipt["order"]["order_id"]
    service = receipt["service_record_ids"][0]
    settlement = receipt["settlements"][0]["settlement_id"]
    staff_order = "/staff/orders/"+order
    settle_path = staff_order+"/settlements/"+settlement
    own_path = store+"/orders/"+order
    svc = "/staff/service-records/"+service
    amount = "80.00"
    time = (datetime.now(timezone.utc)-timedelta(minutes=4)).isoformat(timespec="milliseconds")
    payment = {"order_amount_version":"1","final_receivable_amount":amount,
               "payment_splits":[{"payment_method":"cash","payment_amount":amount}],
               "payment_occurred_at":time}
    def pay(key, body=payment, **kwargs):
        return api("recordInitialPayment","POST",settle_path+"/payments",**staff,key=key,body=body,**kwargs)
    def own_order():
        return api("getOwnOrder","GET",own_path,token=customer)
    # An E2 read adds only the required nullable scenario; the mutation receipt
    # and every original K4 field remain byte-for-value equivalent.
    assert "business_scenario" not in receipt
    assert api("getStaffOrder","GET",staff_order,**staff) == {**receipt,"business_scenario":None}
    pay("k4-too-early",want=409,error="STATE_CONFLICT")
    checks = {p:{"result":"no_obvious_issue"} for p in ("skin","ears","eyes","mouth","nails","coat")}
    checks["check_kind"]="wash_groom"
    begin = {"service_record_version":"1","appointment_version":"3","pre_service_check_items":checks}
    api("startService","POST",svc+"/start",**staff,key="k4-incomplete",
        body={**begin,"pre_service_check_items":{"check_kind":"wash_groom"}},want=422,error="CHECK_REQUIRED")
    api("startService","POST",svc+"/start",**staff,key="k4-start",body=begin)
    assert own_order()["order"]["customer_visible_status"]=="in_progress"
    api("completeService","POST",svc+"/complete",**staff,key="k4-complete",
        body={"service_record_version":"2","post_service_has_new_abnormality":False,"media":None})
    own_service=api("getOwnService","GET",store+"/service-records/"+service,token=customer)
    assert own_service["order_id"]==order and own_service["service_customer_status"]=="completed"
    before=own_order()
    assert before["order"]["customer_visible_status"]=="pending_settlement"
    assert before["order"]["paid_amount"]=="0.00" and before["order"]["final_receivable_amount"]==amount
    assert before["items"][0]["pet_id"]==pet
    print(f"A1-E2E-01..04 appointment={appt} order={order} service={service} settlement={settlement} before=completed/unpaid/0.00",flush=True)

    def facts():
        return sql(f"""SELECT o.order_amount_version,s.final_receivable_amount,s.settlement_status,
          (SELECT COUNT(*) FROM payment_record),(SELECT COUNT(*) FROM payment_split),
          (SELECT COUNT(*) FROM wallet_ledger),(SELECT COUNT(*) FROM coupon_redemption),(SELECT COUNT(*) FROM inventory_movement),
          (SELECT COUNT(*) FROM audit_log WHERE action_key='payment.initial'),
          (SELECT COUNT(*) FROM outbox_event WHERE event_type='payment.initial'),
          (SELECT COUNT(*) FROM idempotency_record WHERE action_key LIKE 'payment.initial.%')
          FROM consumption_order o JOIN order_settlement s USING(store_id,order_id) WHERE o.order_id={order}""")
    untouched=facts()
    assert untouched.split("\t")==["1","80.00","pending"]+["0"]*8
    pay("k4-assert",{**payment,"final_receivable_amount":"70.00","payment_splits":[{"payment_method":"cash","payment_amount":"70.00"}]},
        want=409,error="RECEIVABLE_AMOUNT_CONFLICT")
    pay("k4-version",{**payment,"order_amount_version":"2"},want=409,error="VERSION_CONFLICT")
    pay("k4-no-time",{k:v for k,v in payment.items() if k!="payment_occurred_at"},want=400,error="INVALID_REQUEST")
    pay("k4-sum-bad",{**payment,"payment_splits":[{"payment_method":"cash","payment_amount":"79.99"}]},want=422,error="PAYMENT_TOTAL_MISMATCH")
    pay("k4-override",{**payment,"customer_id":"910001"},want=400,error="INVALID_REQUEST")
    pay("k4-m3-wallet",{**payment,"payment_splits":[{"payment_method":"wallet","payment_amount":amount}]},
        want=503,error="DEPENDENCY_UNAVAILABLE")
    api("getStaffSettlement","GET",f"/staff/orders/999999/settlements/{settlement}",**staff,want=404,error="NOT_FOUND")
    sql("UPDATE staff SET staff_status='disabled',staff_session_generation=staff_session_generation+1 WHERE staff_id=910001")
    pay("k4-disabled",want=401,error="SESSION_REVOKED")
    sql("UPDATE staff SET staff_status='active',staff_session_generation=staff_session_generation+1 WHERE staff_id=910001")
    pay("k4-old-session",want=401,error="SESSION_REVOKED")
    staff["token"]=login("staff","owner")["access_token"]
    # A different staff member records the money. Performance stays with the original assignee.
    sql("""INSERT INTO staff(staff_id,store_id,platform_user_id,staff_role,staff_status,staff_display_name,created_at)
           VALUES(920002,910001,910001,'store_staff','active','cashier',UTC_TIMESTAMP(3));
           INSERT INTO active_staff_membership(platform_user_id,store_id,staff_id,staff_role) VALUES(910001,910001,920002,'store_staff');
           UPDATE wechat_binding SET platform_user_id=910001 WHERE appid='YOUR_STAFF_APPID' AND openid='newpet-k1-owner'""")
    staff["token"]=login("staff","owner")["access_token"]
    sql("CREATE TRIGGER k4_fail_delivery BEFORE INSERT ON outbox_event FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='K4 rollback probe'",admin=True)
    try:
        pay("k4-recover",want=500,error="INTERNAL_ERROR")
    finally:
        sql("DROP TRIGGER k4_fail_delivery",admin=True)
    assert facts()==untouched
    gate=Barrier(2)
    with_nulls={**payment,"coupon_lock_token":None,
                "payment_splits":[{**payment["payment_splits"][0],"external_collection_id":None}]}
    def parallel(key):
        gate.wait()
        try:
            return pay(key,with_nulls,want=201)
        except AssertionError as exc:
            assert exc.args[0]==("recordInitialPayment",409,"VERSION_CONFLICT",201), exc
            return None
    keys=["k4-recover","k4-compete"]
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(parallel,keys))
    assert sum(r is not None for r in results)==1
    paid=next(r for r in results if r)
    winning=keys[results.index(paid)]
    assert pay(winning,with_nulls,want=201)==paid
    pay(winning,{**payment,"payment_splits":[{"payment_method":"wechat","payment_amount":amount}]},want=409,error="IDEMPOTENCY_CONFLICT")
    pay("k4-again-paid",{**payment,"order_amount_version":"2"},want=409,error="STATE_CONFLICT")
    assert facts().split("\t")==["2","80.00","paid","1","1","0","0","0","1","1","1"]
    scoped=sql(f"""SELECT o.customer_scope_id,p.customer_scope_id,t.customer_scope_id,p.payment_record_id,t.payment_method,
        p.total_payment_amount,t.payment_amount,p.payment_occurred_at='{time[:23].replace('T',' ')}',
        o.order_performance_staff_id,p.payment_confirmed_by_staff_id FROM consumption_order o JOIN payment_record p USING(store_id,order_id)
        JOIN payment_split t USING(store_id,payment_record_id) WHERE o.order_id={order}""").split("\t")
    assert scoped[0]==scoped[1]==scoped[2] and scoped[0]!="0"
    assert scoped[3:]==[paid["payment_record_id"],"cash",amount,amount,"1","910001","920002"],scoped
    # Use a fresh payment row to isolate the parent FK from existing splits that also protect the scope.
    invalid_scope = {
        "fk_payment_customer_order": f"""INSERT INTO payment_record(store_id,order_id,customer_id,settlement_id,
            record_kind,total_payment_amount,payment_occurred_at,payment_confirmed_at,payment_confirmed_by_staff_id,verified_fact_ref)
            VALUES(910001,{order},NULL,{settlement},'supplement_collection',1,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),910001,'scope-probe')""",
        "fk_split_payment_customer": f"UPDATE payment_split SET customer_id=NULL WHERE payment_record_id={scoped[3]}",
    }
    for constraint, statement in invalid_scope.items():
        try:
            sql(statement)
        except RuntimeError as exc:
            assert "1452" in str(exc) and constraint in str(exc),exc
        else:
            raise AssertionError(f"{constraint} accepted an anonymous child on a bound order")
    assert facts().split("\t")==["2","80.00","paid","1","1","0","0","0","1","1","1"]
    assert paid["settlement"]==api("getStaffSettlement","GET",settle_path,**staff)
    staff_paid=api("getStaffOrder","GET",staff_order,**staff)
    after=own_order()
    assert after["order"]==staff_paid["order"]
    assert after["order"]["customer_visible_status"]=="completed" and after["order"]["payment_status"]=="paid"
    assert after["order"]["paid_amount"]==amount and after["settlements"][0]["paid_amount"]==amount
    recorded_at=sql(f"SELECT payment_confirmed_at FROM payment_record WHERE payment_record_id={scoped[3]}")
    assert sql(f"SELECT payment_occurred_at<payment_confirmed_at FROM payment_record WHERE payment_record_id={scoped[3]}")=="1"
    print(f"A1-E2E-05..06 UTC_recorded_at={recorded_at} credited_staff={scoped[8]} cashier={scoped[9]} payment={scoped[3]} scope(parent/payment/split)={scoped[:3]} actual_time={time} "
          f"after={facts().split(chr(9))} audit_request="+sql("SELECT related_request_id FROM audit_log WHERE action_key='payment.initial'"),flush=True)

    # Same time, different ID: paginate the customer's orders without using an anchor-row lookup.
    other_pet=api("createOwnedPet","POST","/customer/pets",token=customer,key="k4-sibling-pet",
                  body={"pet_name":"Sibling","pet_type":"dog"},want=201)["pet_id"]
    booking["items"].append({"pet_id":other_pet,"service_item_id":"910002"})
    multi=convert(book("k4-another"),"k4-other")
    second=multi["order"]["order_id"]
    multi_settle=f"/staff/orders/{second}/settlements/"+multi["settlements"][0]["settlement_id"]
    two_tenders={**payment,"final_receivable_amount":"200.00",
                 "payment_splits":[{"payment_method":"wechat","payment_amount":"150.00"},
                                   {"payment_method":"cash","payment_amount":"50.00"}]}
    for n, sid in enumerate(multi["service_record_ids"]):
        prefix="/staff/service-records/"+sid
        api("startService","POST",prefix+"/start",**staff,key=f"k4-sibling-start-{n}",body={**begin,"appointment_version":str(3+n)})
        api("completeService","POST",prefix+"/complete",**staff,key=f"k4-sibling-finish-{n}",
            body={"service_record_version":"2","post_service_has_new_abnormality":False})
        if n==0:
            api("recordInitialPayment","POST",multi_settle+"/payments",**staff,key="k4-sibling-wait",
                body=two_tenders,want=409,error="STATE_CONFLICT")
    api("recordInitialPayment","POST",multi_settle+"/payments",**staff,key="k4-duplicate-tender",
        body={**two_tenders,"payment_splits":[{"payment_method":"cash","payment_amount":"100.00"}]*2},want=400,error="INVALID_REQUEST")
    multi_paid=api("recordInitialPayment","POST",multi_settle+"/payments",**staff,key="k4-sibling-paid",body=two_tenders,want=201)
    assert multi_paid["settlement"]["paid_amount"]=="200.00"
    assert sql("SELECT GROUP_CONCAT(CONCAT(payment_method,'=',payment_amount) ORDER BY split_slot) "
               f"FROM payment_split WHERE payment_record_id={multi_paid['payment_record_id']}")=="wechat=150.00,cash=50.00"
    sql(f"UPDATE consumption_order SET created_at=(SELECT t.at FROM (SELECT created_at at FROM consumption_order WHERE order_id={order}) t) WHERE order_id={second}")
    page=api("listOwnOrders","GET",store+"/orders?order_type=wash_groom&limit=1",token=customer)
    assert page["items"][0]["order_id"]==second and page["next_cursor"]
    cursor=quote(page["next_cursor"],safe="")
    tail=api("listOwnOrders","GET",store+"/orders?order_type=wash_groom&limit=1&cursor="+cursor,token=customer)
    assert tail["items"]==[after["order"]] and tail["next_cursor"] is None
    api("listOwnOrders","GET",store+"/orders?order_type=product&cursor="+cursor,token=customer,want=400,error="INVALID_REQUEST")
    api("listOwnOrders","GET",store+"/orders?order_type=wash_groom&cursor="+cursor,token=outsider,want=400,error="INVALID_REQUEST")
    assert not api("listOwnOrders","GET",store+"/orders",token=outsider)["items"]
    api("getOwnOrder","GET",own_path,token=outsider,want=404,error="NOT_FOUND")
    api("getOwnOrder","GET",own_path.replace("stores/910001","stores/999999"),token=customer,want=404,error="NOT_FOUND")
    sql("UPDATE wechat_binding SET platform_user_id=910002 WHERE appid='YOUR_STAFF_APPID' AND openid='newpet-k1-owner'")
    sql("""INSERT INTO store(store_id,merchant_id,store_name,store_address,registered_mobile,store_business_hours,store_temporary_closures,created_at)
           SELECT 920001,920001,'other',store_address,registered_mobile,store_business_hours,JSON_ARRAY(),created_at FROM store WHERE store_id=910001;
           INSERT INTO staff(staff_id,store_id,platform_user_id,staff_role,staff_status,staff_display_name,created_at)
           VALUES(920001,920001,910002,'merchant_owner','active','other',UTC_TIMESTAMP(3));
           UPDATE active_staff_membership SET store_id=920001,staff_id=920001 WHERE platform_user_id=910002""")
    foreign={"audience":"staff","token":login("staff","owner")["access_token"]}
    api("getStaffOrder","GET",staff_order,**foreign,want=404,error="NOT_FOUND")
    api("getStaffSettlement","GET",settle_path,**foreign,want=404,error="NOT_FOUND")
    api("recordInitialPayment","POST",settle_path+"/payments",**foreign,key="k4-cross-store",body=payment,want=404,error="NOT_FOUND")
    sql("UPDATE active_staff_membership SET store_id=910001,staff_id=910001 WHERE platform_user_id=910002")
    sql("DELETE FROM active_staff_membership WHERE platform_user_id=910001 AND staff_id=920002")
    print("PASS six K4 contract operations, original ledger, scope, retry/rollback, concurrency, revocation, private DTOs and cursor isolation",flush=True)


if __name__=="__main__":
    main(exercise, "verify_k4_clients.cjs")
