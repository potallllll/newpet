"""M3.2-D foundation only: four draft operations on true paid boarding batches.
Does not certify either refund confirmation, wallets, coupon recovery, or either frontend.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from verify_k2 import http_client, main


def exercise(base, sql):
    seen = set()
    call = http_client(base, seen)

    def login(name, role="staff"):
        auth = call("exchangeWeChat", "POST", "/auth/wechat/exchange", audience=role,
                    body={"wx_login_code": "local-"+name})
        if auth["state"] == "mobile_required":
            auth = call("verifyWeChatPhone", "POST", "/auth/wechat/phone", audience=role,
                        token=auth["challenge_token"], body={"wx_phone_code": "local-"+name+"-phone"})
        return {"audience": role, "token": auth["access_token"]}

    owner = login("owner")
    guest = login("founder")
    customer = login("customer", "customer")

    def write(op, path, tag, body, *, method="POST", actor=owner, **kw):
        return call(op, method, path, key="m32d-draft-"+tag, body=body, **actor, **kw)

    def get(op, path, actor=owner, **kw):
        return call(op, "GET", path, **actor, **kw)

    write("registerOwnerStore", "/owner/store", "other-shop",
          {"store_name": "D scope test", "store_address": "local-only"}, actor=guest, want=201)
    outside = login("founder")
    invite = write("createStaffInvitation","/owner/staff-invitations","invite",None,want=201)
    join = login("join")
    write("acceptStaffInvitation","/staff-invitations/accept","join",
          {"invite_token":invite["invite_token"],"staff_display_name":"Refund cashier"},actor=join)
    cashier = login("join")

    pet2 = write("createLocalPet", "/staff/customers/910001/pets", "pet-2",
                 {"pet_name":"second","pet_type":"cat","pet_breed":"mixed"},want=201)["pet_id"]
    cutoff = (datetime.now(timezone(timedelta(hours=8)))-timedelta(days=3)).replace(
        hour=3,minute=0,second=0,microsecond=0)
    boarding = write("createBoardingOrder", "/staff/boarding-orders", "admit", {"customer_id":"910001",
        "items":[{"pet_id":pet,"item_original_unit_price":"40.00",
                  "check_in_at":(cutoff-timedelta(hours=1)).isoformat(),
                  "expected_checkout_at":(cutoff+timedelta(days=2)).isoformat(),
                  "boarding_admission_check_status":"no_obvious_issue","boarding_admission_decision":"accepted"}
                 for pet in ("910001",pet2)]},want=201)
    order = boarding["order"]["order_id"]
    path = "/staff/orders/"+order
    batch_ids = []
    for index, stay_id in enumerate(boarding["boarding_ids"]):
        stay = get("getStaffBoarding","/staff/boardings/"+stay_id)
        ov = get("getStaffOrder",path)["order_amount_version"]
        batch = write("confirmBoardingCheckout",path+"/boarding-checkouts","leave-"+str(index),{
            "order_amount_version":ov,"items":[{"boarding_id":stay_id,"row_version":stay["row_version"],
                "check_in_at":stay["check_in_at"],"actual_checkout_at":cutoff.isoformat()}]},want=201)
        assert batch["final_receivable_amount"] == "40.00"
        sid = batch["settlement_id"]
        batch_ids.append(sid)
        settlement_path = path+"/settlements/"+sid
        row = get("getStaffSettlement",settlement_path)
        write("recordInitialPayment",settlement_path+"/payments","pay-"+str(index),{
            "order_amount_version":row["order_amount_version"],"final_receivable_amount":"40.00",
            "payment_splits":[{"payment_method":"cash","payment_amount":"30.00"},
                              {"payment_method":("wechat","alipay")[index],"payment_amount":"10.00"}],
            "payment_occurred_at":(datetime.now(timezone.utc)-timedelta(seconds=2)).isoformat()},want=201)
    first, second = batch_ids
    def draft_path(sid):
        return path+"/settlements/"+sid+"/refund-requests"
    a, b = (draft_path(sid) for sid in batch_ids)
    ov = get("getStaffOrder",path)["order_amount_version"]

    def tender(method, amount):
        return {"refund_method":method,"refund_method_amount":amount}
    def amount(*parts):
        return {"order_amount_version":ov,"refund_allocations":[tender(m,n) for m,n in parts]}

    initial = amount(("cash","6.00"))
    current = "getCurrentRefundRequest"
    create,edit,close = "createRefundRequest","editRefundRequest","closeRefundRequest"
    assert get(current,a) is None and get(current,b) is None

    def facts():
        # All rows in these disposable tables are from this run. Drafts must not affect anything below.
        return sql(f"""SELECT order_amount_version,order_status,
         (SELECT SUM(total_payment_amount) FROM payment_record),
         (SELECT SUM(payment_amount) FROM payment_split),
         (SELECT COUNT(*) FROM refund_record),(SELECT COUNT(*) FROM refund_allocation),
         (SELECT COUNT(*) FROM wallet_ledger),(SELECT COUNT(*) FROM wallet_bonus_allocation),
         (SELECT COUNT(*) FROM inventory_movement),(SELECT COUNT(*) FROM coupon_redemption),
         (SELECT COUNT(*) FROM outbox_event)
         FROM consumption_order WHERE order_id={order}""")
    before = facts()
    for side,absent,allowed in [(a,"alipay","wechat"),(b,"wechat","alipay")]:
        summary=get("getStaffSettlementRefundSummary",side.removesuffix("/refund-requests")+"/refund-summary")
        assert {(r["payment_method"],r["remaining_refundable_amount"]) for r in summary["channels"]}=={("cash","30.00"),(allowed,"10.00")}
        write(create,side,"cross-batch-"+absent,amount((absent,"1.00")),want=422,error="REFUND_LIMIT_EXCEEDED")
    customer_before = get("getOwnOrder","/customer/stores/910001/orders/"+order,customer)
    for tag, body in [
        ("null-list",{**initial,"refund_allocations":None}),
        ("null-version",{**initial,"order_amount_version":None}),
        ("duplicate",amount(("cash","1.00"),("cash","1.00"))),
        ("zero",amount(("cash","0.00"))),("precision",amount(("cash","1.001"))),
        ("extra",{**initial,"refund_reason":"outside draft scope"})]:
        write(create,a,tag,body,want=400,error="INVALID_REQUEST")
    for tag, body in [("absent-method",amount(("alipay","1.00"))),("over-channel",amount(("wechat","10.01")))]:
        write(create,a,tag,body,want=422,error="REFUND_LIMIT_EXCEEDED")
    write(create,a,"bad-ov",{**initial,"order_amount_version":"99"},want=409,error="VERSION_CONFLICT")

    # Different cashiers can race across batches; one per order, never one per cashier or per batch.
    barrier=Barrier(2)
    def race(task):
        p,actor,key=task
        barrier.wait(timeout=10)
        try:
            return write(create,p,key,initial,actor=actor,want=201)
        except AssertionError as exc:
            assert exc.args[0]==(create,409,"STATE_CONFLICT",201),exc
            return None
    competitors=[(a,owner,"race-a"),(b,cashier,"race-b")]
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(race,competitors))
    assert len([r for r in results if r is not None])==1
    idx=next(i for i in range(2) if results[i])
    created=results[idx]
    active,actor,key=competitors[idx]
    other,other_actor,_=competitors[1-idx]
    rid=created["refund_request_id"]
    item=active+"/"+rid
    rv=created["refund_request_version"]
    assert rv=="1" and created["refund_requested_amount"]=="6.00"
    assert get(current,active,other_actor)==created and get(current,other,other_actor) is None
    assert write(create,active,key,initial,actor=actor,want=201)==created
    write(create,active,key,amount(("cash","7.00")),actor=actor,want=409,error="IDEMPOTENCY_CONFLICT")
    write(create,other,"other-blocked",initial,want=409,error="STATE_CONFLICT")
    updated={**amount(("cash","9.00")),"refund_request_version":rv}
    missing_item = other+"/"+rid
    write(edit,missing_item,"wrong-settlement",updated,method="PUT",want=404,error="NOT_FOUND")
    write(edit,item,"cross-store",updated,method="PUT",actor=outside,want=404,error="NOT_FOUND")
    get(current,active,outside,want=404,error="NOT_FOUND")
    write(close,missing_item+"/close","wrong-close",{"order_amount_version":ov,"refund_request_version":rv},
          want=404,error="NOT_FOUND")
    write(edit,item,"stale-draft",{**updated,"refund_request_version":"91"},method="PUT",want=409,error="VERSION_CONFLICT")
    write(edit,item,"stale-order",{**updated,"order_amount_version":"91"},method="PUT",want=409,error="VERSION_CONFLICT")

    assert write(edit,item,"noop",{**initial,"refund_request_version":rv},method="PUT",actor=other_actor)==created
    changed=write(edit,item,"change",updated,method="PUT",actor=other_actor)
    assert changed["refund_request_version"]=="2" and changed["refund_requested_amount"]=="9.00"
    assert write(edit,item,"change",updated,method="PUT",actor=other_actor)==changed
    assert write(edit,item,"noop",{**initial,"refund_request_version":rv},method="PUT",actor=other_actor)==created
    close_body={"order_amount_version":ov,"refund_request_version":"2"}
    write(close,item+"/close","stale-close",{**close_body,"refund_request_version":"1"},want=409,error="VERSION_CONFLICT")
    sql("""CREATE TRIGGER draft_fail_audit BEFORE INSERT ON audit_log FOR EACH ROW
           SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='D draft transaction rollback check'""",admin=True)
    try:
        write(close,item+"/close","close",close_body,want=500,error="INTERNAL_ERROR")
    finally:
        sql("DROP TRIGGER draft_fail_audit",admin=True)
    assert get(current,active)==changed
    assert write(close,item+"/close","close",close_body)=={"acknowledged":True}
    assert get(current,active) is None
    # Closed and subsequent drafts do not change old idempotency receipts.
    new=write(create,other,"after-close",initial,want=201)
    assert new["refund_request_id"]!=rid
    assert write(close,item+"/close","close",close_body)=={"acknowledged":True}
    assert write(create,active,key,initial,actor=actor,want=201)==created
    assert write(edit,item,"change",updated,method="PUT",actor=other_actor)==changed
    write(edit,item,"closed-edit",{**updated,"refund_request_version":"3"},method="PUT",want=409,error="STATE_CONFLICT")
    assert sql(f"SELECT request_state,refund_request_version FROM refund_request WHERE refund_request_id={rid}")=="closed\t3"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='refund.draft.close'")=="1"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='refund.draft.edit'")=="1"
    assert facts()==before
    assert get("getOwnOrder","/customer/stores/910001/orders/"+order,customer)==customer_before

    # Historical non-wallet refund facts are seeded exclusively in the disposable database to
    # exercise remaining limits in isolation; this is NOT a test of a confirmed-refund write API.
    sid=batch_ids[1-idx]
    new_item=other+"/"+new["refund_request_id"]
    sql(f"""START TRANSACTION;
        INSERT INTO refund_record(store_id,order_id,settlement_id,refund_requested_amount,refund_reason,
          refunded_at,refund_recorded_at,refund_recorded_by_staff_id)
        VALUES(910001,{order},{sid},25.00,'historical isolated fixture',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),910001);
        SET @record=LAST_INSERT_ID();
        INSERT INTO refund_allocation(store_id,settlement_id,refund_record_id,payment_split_id,refund_method,refund_method_amount)
        SELECT store_id,settlement_id,@record,payment_split_id,'cash',25.00 FROM payment_split
        WHERE store_id=910001 AND settlement_id={sid} AND payment_method='cash'; COMMIT;""")
    # Supplemental seeded prior-channel fixture; actual same-draft competition is exercised
    # separately over real HTTP in verify_m3_2_d.evidence and verify_m3_2_d_posting.
    sql(f"UPDATE consumption_order SET order_amount_version=order_amount_version+1 WHERE order_id={int(order)}")
    after_history=facts()
    def confirm_with(version,key,status,code):
        write("confirmConsumptionRefund",new_item+"/confirm",key,{"order_amount_version":version,
            "refund_request_version":"1","refund_reason":"Stale allocation cap test",
            "refunded_at":datetime.now(timezone.utc).isoformat(timespec="milliseconds")},want=status,error=code)
    confirm_with(ov,"old-order-version",409,"VERSION_CONFLICT")
    ov=get("getStaffOrder",path)["order_amount_version"]
    confirm_with(ov,"fresh-version-over-cap",422,"REFUND_LIMIT_EXCEEDED")
    assert facts()==after_history and get(current,other)["refund_request_id"]==new["refund_request_id"]
    write(edit,new_item,"past-limit",{**amount(("cash","5.01")),"refund_request_version":"1"},
          method="PUT",want=422,error="REFUND_LIMIT_EXCEEDED")
    exact=write(edit,new_item,"remaining-limit",{**amount(("cash","5.00"),(("wechat","alipay")[1-idx],"10.00")),
        "refund_request_version":"1"},method="PUT")
    assert exact["refund_requested_amount"]=="15.00" and facts()==after_history
    assert {current,create,edit,close} <= seen
    print("PASS M3.2-D DRAFT FOUNDATION ONLY: four real API operations, per-channel remaining, "
          "one original order/two batches, version checks, exact replay after close, audit rollback, "
          "store isolation and no financial effects; no refund-confirmation or UI signoff.",flush=True)


if __name__=="__main__":
    main(exercise,client_probe=None,server_env={"NEWPET_WALLET_LOCAL_REFUNDS_ENABLED":"true","NEWPET_WALLET_LOCAL_REFUND_READS_ENABLED":"true"})
