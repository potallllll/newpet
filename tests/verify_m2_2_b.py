"""M2.2-B acceptance. Disposable MySQL/Redis, real HTTP/SQL + real Vue pages, no external accounts.
Run: python tests/verify_m2_2_b.py --java <JDK21 java>. Build JAR and install npm deps first.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from threading import Barrier
from time import monotonic, sleep

from verify_k2 import SPEC, http_client, main

SINGLE = os.environ.get("M22B_SINGLE_ONLY") == "1"
BLOCKED = []
def accepts_store(op):
    for pp in SPEC["paths"].values():
        for operation in pp.values():
            if not isinstance(operation, dict) or operation.get("operationId") != op:
                continue
            for param in operation.get("parameters", []):
                if "$ref" in param:
                    param = SPEC["components"]["parameters"][param["$ref"].split("/")[-1]]
                if param.get("in") == "query" and param["name"] == "store_id":
                    return True
    return False
SCOPED = accepts_store("listOwnMessages") and accepts_store("readOwnMessage")

CHINA = timezone(timedelta(hours=8))
UTC = timezone.utc
OPS = set("""
listStaffBoarding getStaffBoarding createBoardingOrder correctBoardingRate recordBoardingCare
editBoardingCare confirmBoardingCheckout correctBoardingCheckoutTimes listOwnBoardings getOwnBoarding
listOwnMessages readOwnMessage
""".split())


def dt(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def nights(start, end):
    """Independent reference: count the named local-calendar cutoffs, not elapsed 24h periods."""
    first, last = start.astimezone(CHINA).date(), end.astimezone(CHINA).date()
    assert start <= end
    return sum(start < datetime.combine(first + timedelta(days=i), datetime.min.time(), CHINA)
               + timedelta(hours=3) <= end for i in range((last-first).days + 1))


def eventually(read, condition, label, timeout=18):
    until = monotonic() + timeout
    while True:
        value = read()
        if condition(value):
            return value
        if monotonic() >= until:
            raise AssertionError(label)
        sleep(.25)


def problem_shape(packet):
    return {k: v for k, v in packet.items() if k != "request_id"}


def exercise(base, sql):
    seen = set()
    call = http_client(base, seen)

    def login(role, user):
        auth = call("exchangeWeChat", "POST", "/auth/wechat/exchange", audience=role,
                    body={"wx_login_code": "local-" + user})
        if auth["state"] == "mobile_required":
            auth = call("verifyWeChatPhone", "POST", "/auth/wechat/phone", audience=role,
                        token=auth["challenge_token"], body={"wx_phone_code": "local-" + user + "-phone"})
        return {"audience": role, "token": auth["access_token"]}

    staff, owner, stranger = login("staff", "owner"), login("customer", "customer"), login("customer", "new")
    foreign_staff = login("staff", "founder")

    def get(op, path, actor=staff, **kwargs):
        return call(op, "GET", path, **actor, **kwargs)

    def write(op, path, key, body=None, *, actor=staff, method="POST", **kwargs):
        return call(op, method, path, key="m22b-" + key, body=body, **actor, **kwargs)

    foreign_store = write("registerOwnerStore", "/owner/store", "other-store",
                          {"store_name": "复核隔离店", "store_address": "合成地址"}, actor=foreign_staff, want=201)["store_id"]
    foreign_staff = login("staff", "founder")
    bpath = "/staff/boardings/"
    orders = "/staff/orders/"
    own_store = "/customer/stores/910001"
    own_board = own_store + "/boardings"
    assert get("listOwnBoardings", own_board, stranger) == {"items": [], "next_cursor": None}
    get("listOwnBoardings", "/customer/stores/9999999999/boardings", stranger, want=404, error="NOT_FOUND")

    def stay(sid): return get("getStaffBoarding", bpath + sid)
    def mine(sid): return get("getOwnBoarding", own_board + "/" + sid, owner)
    def order(oid): return get("getStaffOrder", orders + oid)
    def batch_path(oid, bid): return orders + oid + "/settlements/" + bid
    def get_batch(oid, bid): return get("getStaffSettlement", batch_path(oid, bid))
    def statuses(oid): return sql(f"SELECT order_status FROM consumption_order WHERE order_id={int(oid)}")
    def members(collection, name): return {r[name] for r in collection}
    def pending(): return members(get("listStaffBoarding", "/staff/boardings?view=pending_settlement")["items"], "boarding_id")
    def active(): return members(get("listStaffBoarding", "/staff/boardings?view=in_store")["items"], "boarding_id")
    def due(): return {(r["kind"], r["resource_id"]) for r in get("getStaffWorkbench", "/staff/workbench")["exception_and_due"]}
    def messages(actor=owner, selected=True):
        scope = "&store_id=910001" if selected and SCOPED else ""
        return get("listOwnMessages", "/messages?limit=50"+scope, actor)["items"]
    def target(kind, id_field, value):
        return lambda m: (m["jump_target"] or {}).get("kind") == kind and (m["jump_target"] or {}).get(id_field) == value
    def wait_msg(predicate):
        return next(m for m in eventually(messages, lambda rows: any(map(predicate, rows)), "outbox projection not delivered")
                    if predicate(m))
    def read(msg, key, actor=owner, *, store="910001", **kw):
        suffix = "?store_id="+store if store and SCOPED else ""
        return write("readOwnMessage", "/messages/" + msg + "/read"+suffix, key, actor=actor, **kw)
    def event_message(kind, subject):
        # Both fields come from our own source fixtures, not from untrusted payload data.
        qry=(f"SELECT CAST(m.message_id AS CHAR) FROM in_app_message m JOIN outbox_event e USING(outbox_event_id) "
             f"WHERE m.recipient_user_id=910001 AND e.store_id=910001 AND e.event_type='{kind}' "
             f"AND e.subject_id='{int(subject)}' ORDER BY m.message_id LIMIT 1")
        return eventually(lambda:sql(qry),bool,"no durable projection for "+kind)
    def fixture_photo(purpose, label):
        assert purpose in {"boarding_care","service_photo"} and label.isalpha()
        # Mimics an already verified, store-owned asset only. The business endpoint attaches it normally.
        sql(f"""INSERT INTO private_media(scope_kind,scope_id,store_id,uploaded_by_user_id,uploaded_by_staff_id,upload_appid,
media_purpose,object_key,media_state,declared_mime,declared_size,object_version,verified_sha256,issued_at,upload_expires_at,verified_at)
VALUES('store',910001,910001,910002,910001,'YOUR_STAFF_APPID','{purpose}','m22b-{label}','verified','image/jpeg',10,
'v1',UNHEX(SHA2('{label}',256)),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 10 MINUTE,UTC_TIMESTAMP(3))""")
        return sql(f"SELECT CAST(private_media_id AS CHAR) FROM private_media WHERE object_key='m22b-{label}'")
    def pet_input(pet, rate, start, expected, **extra):
        return {"pet_id": pet, "item_original_unit_price": rate, "check_in_at": start.isoformat(),
                "expected_checkout_at": expected.isoformat(), "boarding_admission_check_status": "no_obvious_issue",
                "boarding_admission_decision": "accepted", **extra}
    def times(sid, end, start=None):
        row = stay(sid)
        return {"boarding_id": sid, "row_version": row["row_version"], "check_in_at": start or row["check_in_at"],
                "actual_checkout_at": end.isoformat()}
    def checkout(oid, key, entries):
        body = {"order_amount_version": order(oid)["order_amount_version"], "items": entries}
        path = orders + oid + "/boarding-checkouts"
        result = write("confirmBoardingCheckout", path, key, body, want=201)
        assert write("confirmBoardingCheckout", path, key, body, want=201) == result
        assert set(result["boarding_ids"]) == members(entries, "boarding_id")
        assert result["settlement_scope"] == "boarding_batch" and result["settlement_status"] == "pending"
        return result
    def correct(oid, bid, key, entries, *, override=False, **kwargs):
        return write("correctBoardingCheckoutTimes", batch_path(oid,bid)+"/boarding-times", key,
                     {"order_amount_version": get_batch(oid,bid)["order_amount_version"], "items": entries, "audit_reason": None},
                     method="PATCH", transport_patch=override, **kwargs)
    def pay(oid, bid, key):
        path = batch_path(oid,bid) + "/payments"
        row = get_batch(oid,bid)
        amount = row["final_receivable_amount"]
        assert Decimal(amount) > 0
        body = {"order_amount_version":row["order_amount_version"], "final_receivable_amount":amount,
                "payment_splits":[{"payment_method":"cash","payment_amount":amount}],
                "payment_occurred_at":(datetime.now(UTC)-timedelta(seconds=2)).isoformat()}
        result = write("recordInitialPayment", path, key, body, want=201)
        assert write("recordInitialPayment", path, key, body, want=201) == result
        assert result["settlement"]["settlement_id"] == bid and result["settlement"]["paid_amount"] == amount
        assert sql(f"SELECT COUNT(*) FROM payment_record WHERE settlement_id={int(bid)} AND record_kind='initial_settlement'") == "1"
        return result["settlement"]

    # Original customer appointment -> actually admitted by staff. Make its scheduled time past only in
    # this disposable fixture, as the public creation route correctly refuses appointments in the past.
    cutoff = (datetime.now(CHINA) - timedelta(days=3)).replace(hour=3,minute=0,second=0,microsecond=0)
    planned = (datetime.now(CHINA) + timedelta(days=3)).replace(hour=10,minute=15,second=0,microsecond=0)
    appt = write("createAppointment", own_store+"/appointments", "single-book",
                 {"appointment_type":"boarding", "requested_start_at":planned.isoformat(),
                  "boarding_checkout_at":(planned+timedelta(days=2)).isoformat(), "items":[{"pet_id":"910001"}]},
                 actor=owner, want=201)
    aid = appt["appointment_id"]
    apath = "/staff/appointments/"+aid
    confirm_body = {"appointment_version":appt["appointment_version"]}
    confirmed = write("confirmAppointment", apath+"/confirm","single-confirm",confirm_body)
    assert write("confirmAppointment", apath+"/confirm","single-confirm",confirm_body) == confirmed
    assert confirmed["appointment_status"] == "confirmed"
    sql(f"UPDATE appointment SET requested_start_at=UTC_TIMESTAMP(3)-INTERVAL 4 DAY, "
        f"confirmed_start_at=UTC_TIMESTAMP(3)-INTERVAL 4 DAY WHERE appointment_id={int(aid)}")
    assert get("getStaffAppointment", apath)["appointment_status"] == "confirmed"
    assert get("listStaffBoarding","/staff/boardings?view=in_store")["items"] == []
    assert sql(f"SELECT COUNT(*) FROM consumption_order WHERE appointment_id={int(aid)}") == "0"
    admission = pet_input("910001", "31.25", cutoff, cutoff+timedelta(days=1),
                          boarding_admission_check_status="abnormal", boarding_admission_notes="已与主人核对并同意接收",
                          boarding_belongings=["food","leash"])
    v = confirmed["appointment_version"]
    write("convertAppointment", apath+"/convert", "null-rate", {"appointment_version":v,
          "boarded_pets":[{**admission,"item_original_unit_price":None}]}, want=400, error="INVALID_REQUEST")
    assert not active()
    # Without pet-specific confirmation, a boarding reservation cannot convert like a wash order.
    write("convertAppointment",apath+"/convert","missing-pets",{"appointment_version":v},want=422,error="CHECK_REQUIRED")
    assert sql(f"SELECT COUNT(*) FROM consumption_order WHERE appointment_id={int(aid)}")=="0"
    payload = {"appointment_version":v, "boarded_pets":[admission]}
    initial_revision = f"WHERE appointment_id={int(aid)} AND revision_kind='initial'"
    assert sql(f"SELECT revision_status FROM appointment_revision {initial_revision}") == "accepted"
    # An inconsistent confirmed fixture with only a pending initial snapshot must fail closed.
    sql(f"UPDATE appointment_revision SET revision_status='pending' {initial_revision}")
    write("convertAppointment", apath+"/convert", "unaccepted-initial-revision",payload,want=409,error="STATE_CONFLICT")
    assert sql(f"SELECT COUNT(*) FROM consumption_order WHERE appointment_id={int(aid)}") == "0"
    sql(f"UPDATE appointment_revision SET revision_status='accepted' {initial_revision}")
    booked = write("convertAppointment", apath+"/convert", "single-admit",payload,want=201)
    assert write("convertAppointment", apath+"/convert", "single-admit",payload,want=201) == booked
    oid = booked["order"]["order_id"]
    sid, = booked["boarding_ids"]
    assert booked["service_record_ids"] == [] and booked["settlements"] == []
    staff_visit=get("getStaffAppointment",apath)
    customer_visit=get("getOwnAppointment",own_store+"/appointments/"+aid,owner)
    assert staff_visit["appointment_status"]==customer_visit["appointment_status"]=="completed"
    assert int(staff_visit["appointment_version"])==int(customer_visit["appointment_version"])==int(v)+1
    assert statuses(oid)=="open"
    assert sql(f"SELECT appointment_id FROM consumption_order WHERE order_id={int(oid)}") == aid
    assert dt(stay(sid)["check_in_at"]) == cutoff and sid in active() and ("boarding",sid) in due()
    assert stay(sid)["boarding_belongings"] == ["food","leash"]
    assert mine(sid)["boarding_status"] == "boarding"
    assert "boarding_belongings" not in mine(sid)
    assert sid in members(get("listOwnBoardings", own_board, owner)["items"], "boarding_id")
    # Free-standing admission for an already active pet conflicts, not a second stay.
    write("createBoardingOrder","/staff/boarding-orders","active-duplicate",
          {"customer_id":"910001","items":[admission]},want=409,error="STATE_CONFLICT")

    if not SINGLE:
        app_id=event_message("appointment.confirm",aid)
        staff_mail=eventually(lambda: messages(staff),
                              lambda rows: any(m["message_type"]=="staff.appointment.create" for m in rows),
                              "staff appointment message was not delivered")
        staff_notice=next(m for m in staff_mail if m["message_type"]=="staff.appointment.create")
        assert staff_notice["jump_target"]["appointment_id"]==aid
        assert read(staff_notice["message_id"],"staff-appointment-read",staff)=={"acknowledged":True}
        read(staff_notice["message_id"],"staff-notice-as-customer",stranger,want=404,error="NOT_FOUND")
        mids=event_message("boarding.checked_in",sid)
        # Read never writes a treatment decision or acknowledges a service result.
        fact_sql=(f"SELECT CONCAT_WS('|',boarding_status,row_version,CAST(intake_details AS CHAR)) "
                  f"FROM boarding_stay WHERE boarding_id={int(sid)}")
        before=sql(fact_sql); assert "abnormal" in before
        foreign=read(mids,"foreign-read",stranger,want=404,error="NOT_FOUND")
        missing=read("9999999999","missing-read",stranger,want=404,error="NOT_FOUND")
        assert problem_shape(foreign)==problem_shape(missing)
        if SCOPED:
            # Same verified person also legitimately belongs to a SECOND store; selection still limits the inbox.
            sql(f"""INSERT INTO store_customer(store_id,platform_user_id,customer_name,customer_contact_mobile,binding_state,created_at)
SELECT {int(foreign_store)},platform_user_id,'同一顾客的另一家门店',verified_mobile,'bound',UTC_TIMESTAMP(3)
FROM platform_user WHERE platform_user_id=910001""")
            assert not {mids,app_id}&members(get("listOwnMessages","/messages?store_id="+foreign_store,owner)["items"],"message_id")
            assert problem_shape(read(mids,"no-selection",store=None,want=404,error="NOT_FOUND"))==problem_shape(missing)
            staff_wrong=read(mids,"staff-wrong-shop",staff,store=foreign_store,want=404,error="NOT_FOUND")
            assert problem_shape(staff_wrong)==problem_shape(missing)
            get("listOwnMessages","/messages?store_id="+foreign_store,staff,want=404,error="NOT_FOUND")
            # Existing synthetic staff app identity for the SAME person, attached only in the disposable DB.
            sql("""INSERT INTO wechat_binding(appid,openid,platform_user_id,bound_at)
VALUES('YOUR_STAFF_APPID','newpet-m2-join-2',910001,UTC_TIMESTAMP(3))""")
            dual=login("staff","join-2")
            invite=write("createStaffInvitation","/owner/staff-invitations","dual-role-invite",want=201)
            write("acceptStaffInvitation","/staff-invitations/accept","dual-role-accept",
                  {"invite_token":invite["invite_token"],"staff_display_name":"同一人的店员身份"},actor=dual)
            dual=login("staff","join-2")
            identity=get("getSessionContext","/auth/session",dual)
            assert identity["platform_user_id"]=="910001" and identity["staff_context"]["store_id"]=="910001"
            assert mids not in members(messages(dual),"message_id")
            assert problem_shape(read(mids,"wrong-audience-same-person",dual,want=404,error="NOT_FOUND"))==problem_shape(missing)
            assert next(m for m in messages() if m["message_id"]==app_id)["jump_target"]["appointment_id"]==aid
            notice=wait_msg(target("boarding","boarding_id",sid))
            assert mids not in members(messages(selected=False),"message_id")
            wrong=read(mids,"foreign-store-read",store=foreign_store,want=404,error="NOT_FOUND")
            assert problem_shape(wrong)==problem_shape(missing)
            assert not notice["read_status"] and read(mids,"read")=={"acknowledged":True}
            timestamp=sql(f"SELECT read_at FROM in_app_message WHERE message_id={int(mids)}")
            assert timestamp and timestamp!="NULL"
            assert read(mids,"read")==read(mids,"read-again")=={"acknowledged":True}
            assert sql(f"SELECT read_at FROM in_app_message WHERE message_id={int(mids)}")==timestamp
            assert mids not in members(get("listOwnMessages","/messages?unread_only=true&store_id=910001",owner)["items"],"message_id")
            assert next(m for m in messages() if m["message_id"]==mids)["read_status"]
        else:
            assert not {mids,app_id}&members(messages(),"message_id")
            assert problem_shape(read(mids,"no-store-read",want=404,error="NOT_FOUND"))==problem_shape(missing)
            BLOCKED.append("Customer store inbox and read: frozen contract supplies no store selection parameter.")
        assert sql(fact_sql)==before
        assert mids not in members(messages(stranger),"message_id")
    notfound={"want":404,"error":"NOT_FOUND"}
    wrong_customer=get("getOwnBoarding",own_board+"/"+sid,stranger,**notfound)
    wrong_store=get("getOwnBoarding",f"/customer/stores/{foreign_store}/boardings/{sid}",owner,**notfound)
    missing_stay=get("getOwnBoarding",own_board+"/9999999999",owner,**notfound)
    assert problem_shape(wrong_customer)==problem_shape(wrong_store)==problem_shape(missing_stay)
    outside=get("getStaffBoarding",bpath+sid,foreign_staff,**notfound)
    absent=get("getStaffBoarding",bpath+"9999999999",foreign_staff,**notfound)
    assert problem_shape(outside)==problem_shape(absent)

    # Staff may record real backdated care; internal items must not contribute even a quantity/notification.
    cp=bpath+sid+"/care-events"
    private="M22B-private-feeding-marker"
    inner={"boarding_event_type":"other","boarding_event_visibility":"store_internal",
           "boarding_event_content":private,"notify_customer":True,"occurred_at":(cutoff+timedelta(minutes=15)).isoformat()}
    if not SINGLE:
        inner["boarding_event_media_refs"]=[fixture_photo("boarding_care","privatecare")]
    inbox_before=[m["message_id"] for m in messages()] if not SINGLE else []
    event_max=int(sql("SELECT COALESCE(MAX(outbox_event_id),0) FROM outbox_event"))
    write("recordBoardingCare",cp,"null-notify", {**inner,"notify_customer":None},want=400,error="INVALID_REQUEST")
    write("recordBoardingCare",cp,"null-visibility",{**inner,"boarding_event_visibility":None},want=400,error="INVALID_REQUEST")
    hidden=write("recordBoardingCare",cp,"inner",inner,want=201)
    assert write("recordBoardingCare",cp,"inner",inner,want=201)==hidden
    assert hidden["notify_customer"] is True
    assert hidden["boarding_event_id"] in members(stay(sid)["care_timeline"],"boarding_event_id")
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE event_type='boarding.care' AND subject_id='{int(hidden['boarding_event_id'])}'")=="0"
    assert mine(sid)["care_timeline"]==[]
    assert private not in json.dumps(get("listOwnBoardings",own_board,owner),ensure_ascii=False)
    if not SINGLE: assert [m["message_id"] for m in messages()]==inbox_before
    assert sql(f"SELECT COUNT(*) FROM in_app_message WHERE outbox_event_id>{event_max} AND recipient_user_id=910001")=="0"
    visible={**inner,"boarding_event_visibility":"customer_visible","boarding_event_type":"feeding",
             "boarding_event_content":"早餐已喂","occurred_at":(cutoff+timedelta(minutes=20)).isoformat()}
    if not SINGLE:
        hidden_id=hidden["boarding_event_id"]
        # Outbox fixture exercises the projector, not a second message writer. Same exact real
        # event shape as visible photos, plus a notification intent. Private media genuinely exists.
        sql(f"""INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(910001,'m22b-internal-notify-intent','boarding.care','{int(hidden_id)}',
JSON_OBJECT('boarding_id','{int(sid)}','boarding_event_id','{int(hidden_id)}','customer_id','910001',
'notify_customer',CAST('true' AS JSON)),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))""")
        def projected_status():
            return sql("SELECT delivery_state FROM outbox_event WHERE stable_event_key='m22b-internal-notify-intent'")
        eventually(projected_status,lambda state:state=="delivered","internal care fixture was not consumed")
        assert sql("SELECT COUNT(*) FROM in_app_message m JOIN outbox_event o USING(outbox_event_id) "
                   "WHERE o.stable_event_key='m22b-internal-notify-intent'")=="0"
        assert mine(sid)["care_timeline"]==[] and private not in json.dumps(messages(),ensure_ascii=False)
        visible["boarding_event_media_refs"]=[fixture_photo("boarding_care","publiccare")]
    care=write("recordBoardingCare",cp,"visible",visible,want=201)
    assert write("recordBoardingCare",cp,"visible",visible,want=201)==care
    eid=care["boarding_event_id"]
    if not SINGLE:
        public_id=event_message("boarding.care",eid)
        if SCOPED:
            assert read(public_id,"care-read-once")=={"acknowledged":True}
            public_read_at=sql(f"SELECT read_at FROM in_app_message WHERE message_id={int(public_id)}")
        outid=sql(f"SELECT outbox_event_id FROM in_app_message WHERE message_id={int(public_id)}")
        def state():
            return sql(f"SELECT delivery_state FROM outbox_event WHERE outbox_event_id={int(outid)}")
        eventually(state,lambda x:x=="delivered","public projection not finalized")
        sql(f"UPDATE outbox_event SET delivery_state='pending',lease_token=NULL,lease_until=NULL,"
            f"next_attempt_at=UTC_TIMESTAMP(3) WHERE outbox_event_id={int(outid)}")
        eventually(state,lambda x:x=="delivered","re-delivery was not processed")
        assert sql(f"SELECT COUNT(*) FROM in_app_message WHERE outbox_event_id={int(outid)} AND recipient_user_id=910001")=="1"
        if SCOPED:
            assert public_id in members(messages(),"message_id")
            assert sql(f"SELECT read_at FROM in_app_message WHERE message_id={int(public_id)}")==public_read_at
    revised=write("editBoardingCare",cp+"/"+eid,"edit-visible",
                  {**visible,"boarding_event_content":"早餐已喂，饮水正常","row_version":care["row_version"]},method="PUT")
    assert [e["boarding_event_id"] for e in mine(sid)["care_timeline"]]==[eid]
    assert mine(sid)["care_timeline"][0]["boarding_event_content"]==revised["boarding_event_content"]

    if not SINGLE:
        assert mine(sid)["care_timeline"][0]["boarding_event_media_refs"]==visible["boarding_event_media_refs"]
        assert inner["boarding_event_media_refs"][0] not in mine(sid)["care_timeline"][0]["boarding_event_media_refs"]
        if SCOPED:
            # A store can restrict a previously public event. Old messages and an already-successful read
            # idempotency key must recheck current facts; they cannot disclose removed content or thumbnails.
            write("editBoardingCare",cp+"/"+eid,"privatize-photo",
                  {**visible,"boarding_event_visibility":"store_internal","row_version":revised["row_version"]},method="PUT")
            assert mine(sid)["care_timeline"]==[] and public_id not in members(messages(),"message_id")
            revoked=read(public_id,"care-read-once",want=404,error="NOT_FOUND")
            assert problem_shape(revoked)==problem_shape(missing)
            assert sql(f"SELECT read_at FROM in_app_message WHERE message_id={int(public_id)}")==public_read_at

    if not SINGLE:
        sql(f"UPDATE boarding_stay SET expected_checkout_at=UTC_TIMESTAMP(3)+INTERVAL 3 DAY WHERE boarding_id={int(sid)}")
        assert ("boarding",sid) not in due()
        # Text-only public abnormal care sends one important notice; reading it leaves the task pending.
        unusual={"boarding_event_type":"other","boarding_event_visibility":"customer_visible",
                 "boarding_event_content":"主人需知悉","occurred_at":(cutoff+timedelta(minutes=25)).isoformat(),
                 "boarding_abnormal_handling_status":"pending"}
        abnormal=write("recordBoardingCare",cp,"abnormal",unusual,want=201)
        assert abnormal["notify_customer"] is True and ("boarding",sid) in due()
        path=cp+"/"+abnormal["boarding_event_id"]
        notice_id=event_message("boarding.care",abnormal["boarding_event_id"])
        assert next(m for m in messages() if m["message_id"]==notice_id)["message_priority"]=="important"
        assert read(notice_id,"read-abnormal")=={"acknowledged":True}
        assert ("boarding",sid) in due()
        resolve={**unusual,"row_version":abnormal["row_version"],"boarding_abnormal_handling_status":"handled"}
        write("editBoardingCare",path,"handling-needs-result",resolve,method="PUT",want=422,error="CHECK_REQUIRED")
        resolve["boarding_abnormal_handling_result"]="已核对实际情况"
        handled=write("editBoardingCare",path,"handled",resolve,method="PUT")
        assert write("editBoardingCare",path,"handled",resolve,method="PUT")==handled
        handled_row=next(row for row in stay(sid)["care_timeline"] if row["boarding_event_id"]==abnormal["boarding_event_id"])
        assert handled_row["boarding_abnormal_handling_status"]=="handled" and ("boarding",sid) not in due()
        quiet=write("recordBoardingCare",cp,"visible-no-notification",
                    {**visible,"boarding_event_media_refs":[],"notify_customer":False},want=201)
        assert quiet["boarding_event_id"] in members(mine(sid)["care_timeline"],"boarding_event_id")
        assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE event_type='boarding.care' AND subject_id='{int(quiet['boarding_event_id'])}'")=="0"
        print("PASS restored care switches, alert priority, staff resolution, belongings and both review findings",flush=True)

    # Both PATCH forms, nullable reasons, stable NOOP replay even after future rate changes.
    def rate_body(price):
        row=stay(sid)
        return {"order_amount_version":row["order_amount_version"],"row_version":row["row_version"],
                "item_original_unit_price":price,"audit_reason":None}
    rp=bpath+sid+"/daily-rate"; noop=rate_body("31.25")
    original=write("correctBoardingRate",rp,"rate-noop",noop,method="PATCH")
    write("correctBoardingRate",rp,"null-row",{**noop,"row_version":None},method="PATCH",want=400,error="INVALID_REQUEST")
    newrate=write("correctBoardingRate",rp,"rate-new",rate_body("35.50"),method="PATCH",transport_patch=True)
    assert newrate["item_original_unit_price"]=="35.50" and write("correctBoardingRate",rp,"rate-noop",noop,method="PATCH")==original
    write("correctBoardingRate",rp,"stale-different",{**noop,"item_original_unit_price":"48.00"},method="PATCH",want=409,error="VERSION_CONFLICT")
    # Exact 03:00 admission does NOT count that cutoff; same-day 04:00 checkout is zero nights.
    first=checkout(oid,"single-checkout",[times(sid,cutoff+timedelta(hours=1))]); bid=first["settlement_id"]
    assert first["original_receivable_amount"]==first["final_receivable_amount"]=="0.00" and not first["order_on_hold"]
    original_confirmation=stay(sid)["boarding_checkout_confirmed_at"]
    assert original_confirmation and stay(sid)["boarding_billable_nights"]==0
    assert sid not in active() and sid in pending() and ("settlement",bid) in due()
    assert mine(sid)["boarding_status"]=="pending_settlement" and statuses(oid)=="open"
    assert sql(f"SELECT COUNT(*) FROM payment_record WHERE order_id={int(oid)}")=="0"
    write("correctBoardingRate",rp,"departed-no-rate",rate_body("36.00"),method="PATCH",want=409,error="STATE_CONFLICT")
    # Advance real server time, not a timestamp in the DB. The revised actual time legitimately
    # follows the FIRST confirmation, but is never in the future. Preserve the first confirmation.
    early=(cutoff-timedelta(milliseconds=1)).isoformat()
    one=correct(oid,bid,"fix-admission-at",[times(sid,cutoff+timedelta(hours=1),early)])
    assert one["final_receivable_amount"]=="35.50" and stay(sid)["boarding_billable_nights"]==1
    assert stay(sid)["boarding_checkout_confirmed_at"]==original_confirmation
    correct(oid,bid,"no-future-exit",[times(sid,datetime.now(UTC)+timedelta(days=1))],want=422,error="CHECKOUT_TIME_INVALID")
    assert get_batch(oid,bid)==one
    def db_now():
        return dt(sql("SELECT DATE_FORMAT(UTC_TIMESTAMP(3),'%Y-%m-%dT%H:%i:%s.%fZ')"))
    later=eventually(db_now,lambda t:t>dt(original_confirmation),"server clock did not advance")
    fixed=correct(oid,bid,"late-correction",[times(sid,later,cutoff.isoformat())],override=True)
    n=nights(cutoff,later); total=f"{Decimal('35.50')*n:.2f}"
    assert n>=2 and fixed["original_receivable_amount"]==fixed["final_receivable_amount"]==total
    st=stay(sid)
    assert (dt(st["actual_checkout_at"]),st["boarding_billable_nights"],st["boarding_checkout_confirmed_at"])==(later,n,original_confirmation)
    assert correct(oid,bid,"times-noop",[times(sid,later)])["settlement_id"]==bid
    paid=pay(oid,bid,"single-collect")
    assert paid["settlement_status"]=="paid" and statuses(oid)=="completed" and mine(sid)["boarding_status"]=="completed"
    correct(oid,bid,"paid-time-locked",[times(sid,later-timedelta(minutes=1))],want=409,error="STATE_CONFLICT")
    assert get("getOwnOrder",own_store+"/orders/"+oid,owner)["order"]["paid_amount"]==total
    assert sid not in pending() and ("settlement",bid) not in due()
    print("PASS single: original appointment → actual check-in → care → unpaid → same-batch collection → customer history",flush=True)
    if SINGLE:
        print("SINGLE ONLY: no multi-pet, message delivery or frontend pass claimed.",flush=True)
        return

    # A leaves before B; test exactly 03:00:00 (checkout inclusive) and one cutoff on each stay.
    petb=write("createLocalPet","/staff/customers/910001/pets","pet-b",
               {"pet_name":"分批乙","pet_type":"cat","pet_breed":"短毛"},want=201)["pet_id"]
    admissions=[pet_input("910001","40.00",cutoff-timedelta(hours=1),cutoff+timedelta(days=1)),
                pet_input(petb,"27.00",cutoff,cutoff+timedelta(days=2))]
    multi_body={"customer_id":"910001","items":admissions}
    barrier=Barrier(2)
    def repeat(_):
        barrier.wait(timeout=10)
        return write("createBoardingOrder","/staff/boarding-orders","multi-admit",multi_body,want=201)
    with ThreadPoolExecutor(2) as pool:
        multi,replay=list(pool.map(repeat,range(2)))
    assert multi==replay and len(set(multi["boarding_ids"]))==2
    mo=multi["order"]["order_id"]
    bypet={stay(i)["pet_id"]:i for i in multi["boarding_ids"]}; a,b=bypet["910001"],bypet[petb]
    ba=checkout(mo,"A-checkout",[times(a,cutoff)]); sa=ba["settlement_id"]
    assert stay(a)["boarding_billable_nights"]==1 and ba["final_receivable_amount"]=="40.00"
    assert stay(b)["actual_checkout_at"] is None and b in active() and a not in active()
    assert a in pending() and b not in pending() and ("settlement",sa) in due() and ("boarding",b) in due()
    assert not ba["order_on_hold"] and {s["settlement_id"] for s in order(mo)["settlements"]}=={sa}
    assert statuses(mo)=="open"
    path=batch_path(mo,sa)
    adj=write("adjustSettlementReceivable",path+"/receivable","A-adjust",
              {"order_amount_version":ba["order_amount_version"],"final_receivable_amount":"37.25",
               "manual_adjustment_reason":None},method="PATCH")
    assert (adj["original_receivable_amount"],adj["manual_adjustment_amount"])==("40.00","-2.75")
    hold=write("holdSettlement",path+"/hold","A-hold",{"order_amount_version":adj["order_amount_version"],"audit_reason":None})
    assert hold["order_on_hold"] and hold["order_held_at"]
    pa=pay(mo,sa,"A-collect")
    assert not pa["order_on_hold"] and pa["order_hold_released_at"] and pa["order_held_at"]
    assert sa in members(get("listStaffHolds","/staff/holds?hold_state=released")["items"],"settlement_id")
    assert statuses(mo)=="open" and stay(b)["boarding_status"]=="in_store" and mine(a)["boarding_status"]=="completed"
    assert a not in pending() and b in active() and ("settlement",sa) not in due()
    open_bill=get("getOwnOrder",own_store+"/orders/"+mo,owner)
    assert open_bill["order"]["paid_amount"]=="37.25" and open_bill["order"]["payment_status"]!="paid"
    # B still owes independently, even though the only earlier batch has already been paid.
    bb=checkout(mo,"B-checkout",[times(b,cutoff+timedelta(days=1))]); sb=bb["settlement_id"]
    assert sa!=sb and bb["final_receivable_amount"]=="27.00" and stay(b)["boarding_billable_nights"]==1
    assert statuses(mo)=="open" and ("settlement",sb) in due() and not bb["order_on_hold"]
    assert {r["settlement_id"]:r["settlement_status"] for r in order(mo)["settlements"]}=={sa:"paid",sb:"pending"}
    # Isolated coupon-lock fixture, equivalent to M2.2-A. It must block repricing the locked batch.
    sql(f"""INSERT INTO coupon_template(store_id,coupon_name,terms_json) VALUES(910001,'fixture',JSON_OBJECT());
INSERT INTO coupon_instance(store_id,customer_id,coupon_template_id,coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until)
VALUES(910001,910001,LAST_INSERT_ID(),'manual_grant','coupon',JSON_OBJECT(),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 1 DAY);
INSERT INTO coupon_settlement_lock(store_id,coupon_instance_id,customer_id,entitlement_kind,order_id,settlement_id,lock_token,locked_at,lock_expires_at)
VALUES(910001,LAST_INSERT_ID(),910001,'coupon',{int(mo)},{int(sb)},RANDOM_BYTES(16),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 10 MINUTE)""")
    before_b=stay(b)
    correct(mo,sb,"B-locked-time",[times(b,cutoff+timedelta(hours=25))],want=409,error="STATE_CONFLICT")
    assert stay(b)==before_b and get_batch(mo,sb)==bb
    sql(f"DELETE FROM coupon_settlement_lock WHERE store_id=910001 AND settlement_id={int(sb)}")
    pay(mo,sb,"B-collect")
    assert statuses(mo)=="completed" and ("settlement",sb) not in due() and sb!=sa
    assert set(order(mo)["boarding_ids"])=={a,b}
    customer_order=get("getOwnOrder",own_store+"/orders/"+mo,owner)
    assert members(customer_order["settlements"],"settlement_id")=={sa,sb}
    assert customer_order["order"]["paid_amount"]=="64.25"
    assert get_batch(mo,sa)["final_receivable_amount"]=="37.25"
    # Existing wash events also flow through the same outbox. Interrupting and supplementing an already
    # completed result (ordinary wording + comparison photo) must NOT create new messages.
    check={"check_kind":"wash_groom",**{p:{"result":"no_obvious_issue"} for p in ("skin","ears","eyes","mouth","nails","coat")}}
    def quick(key,pet):
        bill=write("createQuickServiceOrder","/staff/service-orders",key,{"customer_id":"910001","entry_kind":"member",
                   "items":[{"pet_id":pet,"service_item_id":"910001","item_original_unit_price":"50.00",
                             "pre_service_check_items":check}]},want=201)
        return bill["service_record_ids"][0]
    service=quick("wash", "910001"); sp="/staff/service-records/"+service
    done_body={"service_record_version":get("getStaffService",sp)["service_record_version"],
               "post_service_has_new_abnormality":True,"new_abnormality_note":"现场已记录异常，请主人核对","service_summary":"服务小结"}
    done=write("completeService",sp+"/complete","wash-done",done_body)
    assert write("completeService",sp+"/complete","wash-done",done_body)==done
    done_mail=event_message("service.complete",service)
    sefact=(f"SELECT CONCAT_WS('|',service_internal_status,CAST(completion_check AS CHAR),result_revision,"
            f"viewed_result_revision) FROM service_record WHERE service_record_id={int(service)}")
    if SCOPED:
        service_before=sql(sefact)
        assert read(done_mail,"wash-read")=={"acknowledged":True} and sql(sefact)==service_before
    pic=fixture_photo("service_photo","washsupplement")
    event_mark=int(sql("SELECT COALESCE(MAX(outbox_event_id),0) FROM outbox_event"))
    write("editServiceResult",sp+"/result","wash-ordinary-final-edit",
          {"service_record_version":done["service_record_version"],"service_summary":"普通说明修订",
           "media":[{"media_asset_ref":pic,"media_stage":"after","comparison_group":"skin"}],"audit_reason":None},method="PATCH")
    # Assert on the durable input, not a short sleep or eventual absence. No notification can be sent later.
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE outbox_event_id>{event_mark} AND subject_id='{int(service)}' "
               "AND event_type LIKE 'service.%'")=="0"
    w2=quick("wash-stop","910001"); wp="/staff/service-records/"+w2
    event_mark=int(sql("SELECT COALESCE(MAX(outbox_event_id),0) FROM outbox_event"))
    write("interruptService",wp+"/interrupt","wash-stop-confirm",
          {"service_record_version":get("getStaffService",wp)["service_record_version"],"audit_reason":None})
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE outbox_event_id>{event_mark} AND subject_id='{int(w2)}' "
               "AND event_type LIKE 'service.%'")=="0"
    print("PASS real appointment/wash/boarding outbox projections, public-photo delivery replay, internal photo+notify flag suppressed",flush=True)
    missing_ops=OPS-seen
    assert not (missing_ops-({"readOwnMessage"} if BLOCKED else set())), "Missing operations: "+str(missing_ops)
    print(f"PASS {len(OPS&seen)}/{len(OPS)} M2.2-B operations returned contract-valid success; multi-pet A/B batches, exact cutoff, hold history, coupon lock",flush=True)


if __name__=="__main__":
    # The API and Vue suites use the same seeded roles. Give each its own Redis and
    # MySQL so back-to-back harness traffic cannot exhaust a production rate bucket.
    main(exercise, None)
    if BLOCKED:
        raise SystemExit("M2.2-B full acceptance NOT complete: "+"; ".join(BLOCKED))
    if not SINGLE:
        main(lambda base, sql: None, "verify_m2_2_b_clients.cjs")
