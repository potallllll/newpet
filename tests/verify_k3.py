"""K3 service lifecycle, transaction and query-count probes on a fresh K1 database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
from urllib.parse import urlencode
from verify_k2 import http_client, main


def appointment_list_read_count(entries):
    """Count reads in the transaction containing the appointment-list CTE."""
    entries = [(thread, " ".join(query.lower().split())) for thread, query in entries]
    anchors = [(idx, thread) for idx, (thread, query) in enumerate(entries)
               if query.startswith("with filtered as (")]
    if len(anchors) != 1:
        raise AssertionError(f"K3 SQL capture: expected one appointment CTE, found {len(anchors)}")
    anchor, connection = anchors[0]

    def boundary(query):
        if query.startswith("set ") and query[4:].replace(" ", "") in ("autocommit=0", "autocommit=1"):
            return "start" if query.endswith("0") else "reset"
        if query in ("begin", "start transaction", "start transaction read only", "start transaction read write"):
            return "start"
        if query in ("commit", "rollback"):
            return "end"
        return None

    same_connection = [(idx, query) for idx, (thread, query) in enumerate(entries) if thread == connection]
    controls = [(idx, kind) for idx, query in same_connection if (kind := boundary(query))]
    before = next(((idx, kind) for idx, kind in reversed(controls) if idx < anchor), None)
    after = next(((idx, kind) for idx, kind in controls if idx > anchor), None)
    if not before or before[1] != "start" or not after or after[1] != "end":
        raise AssertionError(f"K3 SQL capture: missing or ambiguous appointment transaction boundaries: {before}, {after}")
    return sum(before[0] < idx < after[0] and query.startswith(("with ", "select "))
               for idx, query in same_connection)


def exercise(base, sql):
    seen = set()
    api = http_client(base, seen)
    def login(role):
        return api("exchangeWeChat","POST","/auth/wechat/exchange",audience=role,
                   body={"wx_login_code":"local-owner" if role=="staff" else "local-customer"})["access_token"]
    customer, staff = login("customer"), login("staff")
    auth = {"audience":"staff", "token":staff}
    start = (datetime.now(timezone(timedelta(hours=8)))+timedelta(days=2)).replace(hour=11,minute=0,second=0,microsecond=0)
    store = "/customer/stores/910001"
    pet = api("createOwnedPet","POST","/customer/pets",token=customer,body={"pet_name":"K3","pet_type":"dog"},key="k3-second-pet",want=201)
    def book(key):
        return api("createAppointment","POST",store+"/appointments",token=customer,key=key,want=201,body={
            "requested_start_at":start.isoformat(),"appointment_type":"wash",
            "items":[{"pet_id":"910001","service_item_id":"910001"},{"pet_id":pet["pet_id"],"service_item_id":"910002"}]})["appointment_id"]
    def convert(appt,key,version,**want):
        return api("convertAppointment","POST",f"/staff/appointments/{appt}/convert",**auth,key=key,
                   body={"appointment_version":version,"boarded_pets":None},**want)
    appt=book("k3-positive-appointment")
    cancelled=book("k3-cancelled-appointment")
    def links(expected):
        def check(headers):
            assert headers.get("Link")==expected, (headers.get("Link"),expected)
        return check
    api("getOwnAppointment","GET",store+"/appointments/"+appt,token=customer,inspect_headers=links(None))
    convert(appt,"k3-unconfirmed","1",want=409,error="STATE_CONFLICT")
    sql(f"UPDATE appointment SET appointment_status='cancelled' WHERE appointment_id={cancelled}")
    convert(cancelled,"k3-cancelled","1",want=409,error="STATE_CONFLICT")
    api("confirmAppointment","POST",f"/staff/appointments/{appt}/confirm",**auth,key="k3-confirm",body={"appointment_version":"1"})
    # An item retired after confirmation still converts using the accepted revision's price.
    sql("UPDATE service_item SET service_item_enabled=0,reference_price=999 WHERE service_item_id=910002")
    from threading import Barrier
    gate=Barrier(2)
    def race(key):
        gate.wait()
        try:
            return convert(appt,key,"2",want=201)
        except AssertionError as exc:
            assert exc.args[0]==("convertAppointment",409,"VERSION_CONFLICT",201), exc
            return None
    keys=["k3-race-first","k3-race-second"]
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(race,keys))
    assert sum(x is not None for x in results)==1
    order=next(x for x in results if x)
    assert convert(appt,keys[results.index(order)],"2",want=201)==order
    convert(appt,"k3-duplicate","3",want=409,error="STATE_CONFLICT")
    assert sql("SELECT COUNT(*) FROM consumption_order")=="1"
    assert len(order["items"])==2 and len(order["service_record_ids"])==2
    assert order["order"]["final_receivable_amount"]=="200.00" and order["order"]["paid_amount"]=="0.00"
    assert order["settlements"][0]["settlement_scope"]=="whole_order" and order["settlements"][0]["settlement_status"]=="pending"
    sql("UPDATE service_item SET service_item_enabled=1,reference_price=120 WHERE service_item_id=910002")
    print("PASS concurrent distinct keys convert once; same key replays; both pets and snapshot amounts retained; cancelled and pending rejected",flush=True)

    service, other = order["service_record_ids"]
    def targets(prefix):
        return ", ".join(f'<{prefix}/service-records/{sid}>; rel="related"' for sid in (service,other))
    staff_links=links(targets("/api/v1/staff"))
    api("getStaffAppointment","GET","/staff/appointments/"+appt,**auth,inspect_headers=staff_links)
    api("getOwnAppointment","GET",store+"/appointments/"+appt,token=customer,inspect_headers=links(targets("/api/v1"+store)))
    path="/staff/service-records/"+service
    def detail():
        return api("getStaffService","GET",path,**auth)
    def begin(k,body,**want):
        return api("startService","POST",path+"/start",**auth,key=k,body=body,**want)
    def finish(k,body,**want):
        return api("completeService","POST",path+"/complete",**auth,key=k,body=body,**want)
    checks={k:{"result":"no_obvious_issue"} for k in ("skin","ears","eyes","mouth","nails","coat")}
    checks["ears"].update(note=None,tags=None)
    checks.update(check_kind="wash_groom",eyes={"result":"abnormal","note":"pre-existing redness","tags":["eyes"]})
    payload={"service_record_version":"1","appointment_version":"3","pre_service_check_items":checks}
    assert detail()["service_internal_status"]=="not_started"
    begin("k3-missing-six",{**payload,"pre_service_check_items":{"check_kind":"wash_groom"}},want=422,error="CHECK_REQUIRED")
    begin("k3-no-decision",payload,want=422,error="CHECK_REQUIRED")
    begin("k3-stop-choice",{**payload,"pre_service_check_items":{**checks,"owner_decision":"stop"}},want=422,error="CHECK_REQUIRED")
    checks["owner_decision"]="continue"
    begin("k3-old-appointment",{**payload,"appointment_version":"2"},want=409,error="VERSION_CONFLICT")
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='service.start'")=="0"
    sql(f"""INSERT INTO appointment_revision(store_id,customer_id,appointment_id,base_appointment_version,
        revision_kind,revision_status,proposed_start_at,change_deadline_at,initiated_by_type,initiated_by_id,created_at)
        SELECT store_id,customer_id,appointment_id,appointment_version,'change','pending',requested_start_at,
        requested_start_at-INTERVAL 6 HOUR,'customer',910001,UTC_TIMESTAMP(3) FROM appointment WHERE appointment_id={appt}""")
    opened=begin("k3-real-start",payload)
    assert opened==begin("k3-real-start",dict(reversed(list(payload.items()))))
    assert opened["service_internal_status"]=="in_progress" and detail()["pre_service_check_items"]==checks
    assert sql(f"SELECT revision_status FROM appointment_revision WHERE appointment_id={appt} AND revision_kind='change'")=="superseded"
    end={"service_record_version":"2","post_service_has_new_abnormality":False,"service_summary":"K3 completed", "media":None,"new_abnormality_note":None}
    finish("k3-stale-version",{**end,"service_record_version":"1"},want=409,error="VERSION_CONFLICT")
    finish("k3-post-check",{"service_record_version":"2"},want=422,error="CHECK_REQUIRED")
    finish("k3-post-note",{**end,"post_service_has_new_abnormality":True},want=422,error="CHECK_REQUIRED")
    photo={"comparison_group":"skin","media_stage":"before","media_asset_ref":"999999"}
    finish("k3-unverified-media",{**end,"media":[photo]},want=404,error="NOT_FOUND")
    sql("CREATE TRIGGER k3_outbox_failure BEFORE INSERT ON outbox_event FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='K3 rollback probe'",admin=True)
    try:
        finish("k3-real-finish",end,want=500,error="INTERNAL_ERROR")
        assert detail()["service_internal_status"]=="in_progress"
        assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='service.complete'")=="0"
        assert sql("SELECT COUNT(*) FROM idempotency_record WHERE idempotency_key='k3-real-finish'")=="0"
    finally:
        sql("DROP TRIGGER k3_outbox_failure",admin=True)
    finished=finish("k3-real-finish",end)
    assert finished==finish("k3-real-finish",end)
    assert finished["service_internal_status"]=="completed" and detail()["post_service_has_new_abnormality"] is False
    assert detail()["media"]==[] and detail()["new_abnormality_note"] is None
    result=api("getOwnService","GET",store+"/service-records/"+service,token=customer)
    assert result["service_result_version"]=="1" and result["service_summary"]=="K3 completed" and result["media"]==[]
    assert "pre_service_check_items" not in result and "post_service_has_new_abnormality" not in result
    assert sql("SELECT settlement_status FROM order_settlement")=="pending" and sql("SELECT COUNT(*) FROM payment_record")=="0"
    assert sql(f"SELECT service_internal_status FROM service_record WHERE service_record_id={other}")=="not_started"
    assert sql("SELECT GROUP_CONCAT(event_payload->>'$.message_priority' ORDER BY outbox_event_id) FROM outbox_event WHERE event_type IN ('service.start','service.complete')")=="normal,important"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key IN ('service.start','service.complete') AND old_state IS NOT NULL")=="2"
    print("PASS checks, owner decision, version conflict and proposal invalidation; zero photos complete; one audit and notification per transition; owner reads before payment",flush=True)

    # Real, verified private media rows, created inside this disposable DB only.
    parts=("skin","ears","eyes","mouth","nails","coat","full_body")
    slots=[(part,side) for part in parts for side in ("before","after")]
    values=",".join(f"('store',910001,910001,910002,910001,'YOUR_STAFF_APPID','service_photo','k3-{part}-{side}',"
                    "'verified','image/jpeg',10,'v1',UNHEX(SHA2('test',256)),UTC_TIMESTAMP(3),"
                    "UTC_TIMESTAMP(3)+INTERVAL 10 MINUTE,UTC_TIMESTAMP(3))" for part,side in slots)
    sql("""INSERT INTO private_media(scope_kind,scope_id,store_id,uploaded_by_user_id,uploaded_by_staff_id,upload_appid,media_purpose,
        object_key,media_state,declared_mime,declared_size,object_version,verified_sha256,issued_at,upload_expires_at,verified_at) VALUES """+values)
    ids=dict(row.split("\t") for row in sql("SELECT CAST(object_key AS CHAR),private_media_id FROM private_media").splitlines())
    photos=[{"comparison_group":part,"media_stage":side,"media_asset_ref":ids[f"k3-{part}-{side}"]} for part,side in slots]
    normal={**checks,"eyes":{"result":"no_obvious_issue"},"owner_decision":None}
    api("startService","POST","/staff/service-records/"+other+"/start",**auth,key="k3-second-start",body={**payload,"appointment_version":"4","pre_service_check_items":normal})
    assert sql(f"SELECT appointment_version FROM appointment WHERE appointment_id={appt}")=="4"
    api("completeService","POST","/staff/service-records/"+other+"/complete",**auth,key="k3-second-complete",
        body={**end,"post_service_has_new_abnormality":True,"new_abnormality_note":"nail","service_summary":None,"media":photos})
    canonical=lambda rows: sorted((r["comparison_group"],r["media_stage"],r["media_asset_ref"]) for r in rows)
    assert canonical(api("getStaffService","GET","/staff/service-records/"+other,**auth)["media"])==canonical(photos)
    assert canonical(api("getOwnService","GET",store+"/service-records/"+other,token=customer)["media"])==canonical(photos)
    newbie=api("exchangeWeChat","POST","/auth/wechat/exchange",body={"wx_login_code":"local-new"})["challenge_token"]
    outsider=api("verifyWeChatPhone","POST","/auth/wechat/phone",token=newbie,body={"wx_phone_code":"local-new-phone"})["access_token"]
    api("getOwnService","GET",store+"/service-records/"+service,token=outsider,want=404,error="NOT_FOUND")
    api("getOwnService","GET","/customer/stores/999999/service-records/"+service,token=customer,want=404,error="NOT_FOUND")

    api("getOwnAppointment","GET",store+"/appointments/"+appt,token=outsider,want=404,error="NOT_FOUND",inspect_headers=links(None))
    # A second employee opens the original appointment on a different session, without the converting employee's receipt.
    coworker=api("getSessionContext","GET","/auth/session",token=outsider)["platform_user_id"]
    sql(f"""INSERT INTO staff(staff_id,store_id,platform_user_id,staff_role,staff_status,staff_display_name,created_at)
        VALUES(920002,910001,{coworker},'store_staff','active','coworker',UTC_TIMESTAMP(3));
        INSERT INTO active_staff_membership(platform_user_id,store_id,staff_id,staff_role) VALUES ({coworker},910001,920002,'store_staff');
        UPDATE wechat_binding SET platform_user_id={coworker} WHERE appid='YOUR_STAFF_APPID' AND openid='newpet-k1-owner'""")
    colleague={"audience":"staff","token":login("staff")}
    assert api("getSessionContext","GET","/auth/session",**colleague)["staff_context"]["staff_id"]=="920002"
    api("getStaffAppointment","GET","/staff/appointments/"+appt,**colleague,inspect_headers=staff_links)
    assert api("getStaffService","GET",path,**colleague)["post_service_has_new_abnormality"] is False
    sql("UPDATE wechat_binding SET platform_user_id=910002 WHERE appid='YOUR_STAFF_APPID' AND openid='newpet-k1-owner'")
    # Move the synthetic staff member's active membership to a second store and issue a fresh session.
    sql("""INSERT INTO store(store_id,merchant_id,store_name,store_address,registered_mobile,store_business_hours,store_temporary_closures,created_at)
           SELECT 920001,920001,'other',store_address,registered_mobile,store_business_hours,JSON_ARRAY(),created_at FROM store WHERE store_id=910001;
           INSERT INTO staff(staff_id,store_id,platform_user_id,staff_role,staff_status,staff_display_name,created_at)
           VALUES(920001,920001,910002,'merchant_owner','active','test',UTC_TIMESTAMP(3));
           UPDATE active_staff_membership SET store_id=920001,staff_id=920001 WHERE platform_user_id=910002""")
    other_auth={"audience":"staff","token":login("staff")}
    api("getStaffAppointment","GET","/staff/appointments/"+appt,**other_auth,want=404,error="NOT_FOUND",inspect_headers=links(None))
    for route in (path,"/staff/service-records/999999"):
        packet=api("getStaffService","GET",route,**other_auth,want=404,error="NOT_FOUND")
        assert packet["status"]==404
    api("startService","POST",path+"/start",**other_auth,key="k3-wrong-store",body=payload,want=404,error="NOT_FOUND")
    api("convertAppointment","POST",f"/staff/appointments/{appt}/convert",**other_auth,key="k3-wrong-appt",
        body={"appointment_version":"5"},want=404,error="NOT_FOUND")
    sql("UPDATE active_staff_membership SET store_id=910001,staff_id=910001 WHERE platform_user_id=910002")
    print("PASS all 14 verified photo slots, authorized multi-pet links and second employee access, foreign and missing services return the same 404",flush=True)

    token_hash=hashlib.sha256(staff.encode()).hexdigest()
    match=f" WHERE token_digest=UNHEX('{token_hash}')"
    expires=lambda: sql("SELECT idle_expires_at FROM auth_miniapp_session"+match)
    def session(_):
        return api("getSessionContext","GET","/auth/session",**auth)["staff_context"]["store_id"]
    # Count physical changes to this session instead of inferring throttling from rounded time.
    sql("CREATE TABLE k3_test_renewals(n INT NOT NULL); INSERT INTO k3_test_renewals VALUES(0)",admin=True)
    sql(f"""CREATE TRIGGER k3_test_renew AFTER UPDATE ON auth_miniapp_session FOR EACH ROW
        UPDATE k3_test_renewals SET n=n+1 WHERE NEW.token_digest=UNHEX('{token_hash}')
        AND OLD.idle_expires_at < NEW.idle_expires_at""",admin=True)
    initial=expires()
    with ThreadPoolExecutor(8) as pool: assert set(pool.map(session,range(16)))=={"910001"}
    assert expires()==initial and sql("SELECT n FROM k3_test_renewals")=="0"
    sql("UPDATE auth_miniapp_session SET issued_at=UTC_TIMESTAMP(3)-INTERVAL 40 MINUTE,hard_expires_at=UTC_TIMESTAMP(3)+INTERVAL 680 MINUTE,idle_expires_at=UTC_TIMESTAMP(3)+INTERVAL 80 MINUTE"+match)
    overdue=expires()
    with ThreadPoolExecutor(8) as pool: assert set(pool.map(session,range(16)))=={"910001"}
    assert expires()>overdue and sql("SELECT n FROM k3_test_renewals")=="1"
    sql("DROP TRIGGER k3_test_renew; DROP TABLE k3_test_renewals",admin=True)
    batch=[book("k3-batch-list-"+str(i)) for i in range(5)]
    first=batch[0]
    api("confirmAppointment","POST",f"/staff/appointments/{first}/confirm",**auth,key="k3-batch-confirm",body={"appointment_version":"1"})
    sql(f"""INSERT INTO appointment_revision(store_id,customer_id,appointment_id,base_appointment_version,revision_kind,
        revision_status,proposed_start_at,change_deadline_at,initiated_by_type,initiated_by_id,created_at)
        SELECT store_id,customer_id,appointment_id,appointment_version,'change','pending',requested_start_at-INTERVAL 1 MINUTE,
        requested_start_at-INTERVAL 6 HOUR,'customer',910001,UTC_TIMESTAMP(3) FROM appointment WHERE appointment_id={first};
        SET @proposal=LAST_INSERT_ID();
        INSERT INTO appointment_revision_item(store_id,customer_id,appointment_revision_id,line_no,store_pet_id,service_item_id,service_item_snapshot)
        SELECT i.store_id,i.customer_id,@proposal,i.line_no,i.store_pet_id,i.service_item_id,i.service_item_snapshot
        FROM appointment_revision_item i JOIN appointment_revision r ON r.appointment_revision_id=i.appointment_revision_id
        WHERE r.appointment_id={first} AND r.revision_kind='initial'""")
    def query_count(limit):
        sql("SET GLOBAL log_output='TABLE';SET GLOBAL general_log=ON",admin=True)
        try:
            marker=sql("SELECT UTC_TIMESTAMP(6)",admin=True)
            page=api("listStaffAppointments","GET","/staff/appointments?"+urlencode({"view":"pending","limit":limit}),**auth)
            proposal=page["items"][0]
            assert proposal["appointment_status"]=="awaiting_store" and len(proposal["active_proposal"]["items"])==2
            assert "customer_contact_mobile" not in proposal and "pet_name" not in proposal["active_proposal"]["items"][0]
            assert len(page["items"])==limit and all(len(row["items"])==2 for row in page["items"])
            events=sql(f"""SELECT thread_id,HEX(argument) FROM mysql.general_log WHERE event_time>='{marker}'
                          AND command_type IN ('Query','Execute') ORDER BY event_time""",admin=True)
            entries=[(thread,bytes.fromhex(hex_sql).decode("utf8",errors="replace").lstrip().lower())
                     for thread,hex_sql in (line.split("\t") for line in events.splitlines())]
            # The pool can reuse the same connection for background work before or after this request.
            return appointment_list_read_count(entries)
        finally:
            sql("SET GLOBAL general_log=OFF",admin=True)
    one, five=query_count(1),query_count(5)
    assert 3<=one==five, (one,five)
    print(f"PASS 16 concurrent fresh and due session GETs; appointment list: {one} SELECTs for 1 or 5 rows including authorization",flush=True)


if __name__=="__main__":
    main(exercise, "verify_k3_clients.cjs")
