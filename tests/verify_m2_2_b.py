"""M2.2-B HTTP and database acceptance with isolated MySQL and Redis."""
from datetime import datetime, time, timedelta, timezone
import time as elapsed

from verify_k2 import http_client, main

CHINA = timezone(timedelta(hours=8))
STORE = "910001"
STAFF_STAY = "/staff/boardings"
CUSTOMER_STAY = f"/customer/stores/{STORE}/boardings"
CUSTOMER_APPOINTMENTS = f"/customer/stores/{STORE}/appointments"
BOARDING_OPERATIONS = set("""
listStaffBoarding getStaffBoarding createBoardingOrder correctBoardingRate recordBoardingCare editBoardingCare
confirmBoardingCheckout correctBoardingCheckoutTimes listOwnBoardings getOwnBoarding listOwnMessages readOwnMessage
""".split())


def exercise(base, sql):
    seen = set()
    api = http_client(base, seen)

    def login(audience, person):
        state = api("exchangeWeChat", "POST", "/auth/wechat/exchange", audience=audience,
                    body={"wx_login_code": "local-" + person})
        if state["state"] == "mobile_required":
            state = api("verifyWeChatPhone", "POST", "/auth/wechat/phone", audience=audience,
                        token=state["challenge_token"], body={"wx_phone_code": f"local-{person}-phone"})
        return dict(audience=audience, token=state["access_token"])

    employee = login("staff", "owner")
    customer = login("customer", "customer")
    outsider = login("customer", "new")

    def get(op, path, actor=employee, **kwargs):
        return api(op, "GET", path, **actor, **kwargs)

    def write(op, path, key, body=None, actor=employee, method="POST", **kwargs):
        return api(op, method, path, **actor, key="m22b-" + key, body=body, **kwargs)

    def purchase(order, batch, tag, **kwargs):
        return write("recordInitialPayment",
                     f"/staff/orders/{order}/settlements/{batch['settlement_id']}/payments", tag,
                     {"order_amount_version": batch["order_amount_version"],
                      "final_receivable_amount": batch["final_receivable_amount"],
                      "payment_occurred_at": (datetime.now(timezone.utc)-timedelta(seconds=2)).isoformat(),
                      "payment_splits": [{"payment_method": "cash", "payment_amount": batch["final_receivable_amount"]}]},
                     **kwargs)

    today = datetime.now(CHINA).date()
    def at(offset, hour, minute=0, sec=0):
        return datetime.combine(today+timedelta(days=offset), time(hour, minute, sec), CHINA).isoformat()

    def entry(pet, rate="80.00", start=None, expected=None, **fields):
        return {"pet_id": pet, "item_original_unit_price": rate, "check_in_at": start or at(-3, 2),
                "expected_checkout_at": expected or at(1, 10), "boarding_admission_check_status": "no_obvious_issue",
                "boarding_admission_decision": "accepted", **fields}

    def checkout_item(stay, departure, check_in=None):
        return dict(boarding_id=stay["boarding_id"], row_version=stay["row_version"],
                    check_in_at=check_in or stay["check_in_at"], actual_checkout_at=departure)

    def care(body=None, **fields):
        return {"boarding_event_type": "feeding", "boarding_event_visibility": "customer_visible",
                "occurred_at": at(-3, 2, 30), **(body or {}), **fields}

    booked = write("createAppointment", CUSTOMER_APPOINTMENTS, "book-single",
                   {"appointment_type": "boarding", "requested_start_at": at(2, 10),
                    "boarding_checkout_at": at(3, 10), "items": [{"pet_id": "910001"}]}, actor=customer, want=201)
    appt_path = "/staff/appointments/" + booked["appointment_id"]
    confirmed = write("confirmAppointment", appt_path + "/confirm", "confirm-single",
                      {"appointment_version": booked["appointment_version"]})
    assert get("listOwnBoardings", CUSTOMER_STAY, customer)["items"] == []
    convert = {"appointment_version": confirmed["appointment_version"]}
    write("convertAppointment", appt_path + "/convert", "missing-admission", convert,
          want=422, error="CHECK_REQUIRED")
    convert["boarded_pets"] = [entry("910001", boarding_belongings=["food", "leash"])]
    admitted = write("convertAppointment", appt_path + "/convert", "admission", convert, want=201)
    assert write("convertAppointment", appt_path + "/convert", "admission", convert, want=201) == admitted
    order = admitted["order"]["order_id"]
    boarding = admitted["boarding_ids"][0]
    assert sql(f"SELECT appointment_id FROM consumption_order WHERE order_id={order}") == booked["appointment_id"]
    assert get("getOwnAppointment", CUSTOMER_APPOINTMENTS+"/"+booked["appointment_id"], customer)["appointment_status"] == "completed"
    staff = get("getStaffBoarding", f"{STAFF_STAY}/{boarding}")
    assert staff["boarding_belongings"] == ["food", "leash"]
    assert get("getOwnBoarding", f"{CUSTOMER_STAY}/{boarding}", customer)["boarding_status"] == "boarding"
    care_url = f"{STAFF_STAY}/{boarding}/care-events"
    feeding = write("recordBoardingCare", care_url, "feeding", care(boarding_event_content="已喂主粮"), want=201)
    assert write("recordBoardingCare", care_url, "feeding", care(boarding_event_content="已喂主粮"), want=201) == feeding
    assert get("getOwnBoarding", f"{CUSTOMER_STAY}/{boarding}", customer)["care_timeline"][0]["boarding_event_id"] == feeding["boarding_event_id"]
    payload = {"order_amount_version": staff["order_amount_version"], "items": [checkout_item(staff, at(-3, 3))]}
    batch = write("confirmBoardingCheckout", f"/staff/orders/{order}/boarding-checkouts", "first-confirm", payload, want=201)
    assert write("confirmBoardingCheckout", f"/staff/orders/{order}/boarding-checkouts", "first-confirm", payload, want=201) == batch
    assert batch["settlement_status"] == "pending" and batch["final_receivable_amount"] == "80.00"
    assert get("getOwnBoarding", f"{CUSTOMER_STAY}/{boarding}", customer)["boarding_status"] == "pending_settlement"
    assert any(row["resource_id"] == batch["settlement_id"] for row in
               get("getStaffWorkbench", "/staff/workbench")["exception_and_due"] if row["kind"] == "settlement")
    paid = purchase(order, batch, "single-collect", want=201)
    assert paid["settlement"]["settlement_status"] == "paid"
    assert get("getOwnBoarding", f"{CUSTOMER_STAY}/{boarding}", customer)["boarding_status"] == "completed"
    assert get("getOwnOrder", f"/customer/stores/{STORE}/orders/{order}", customer)["order"]["paid_amount"] == "80.00"
    assert sql(f"SELECT COUNT(*) FROM payment_record WHERE order_id={order}") == "1"
    get("getOwnBoarding", f"{CUSTOMER_STAY}/{boarding}", outsider, want=404, error="NOT_FOUND")
    print("PASS single boarding: linked appointment, admission checks, care, 03:00 checkout, original payment and customer readback",
          flush=True)


    contenders = login("staff", "founder")
    foreign = write("registerOwnerStore", "/owner/store", "other-store",
                    {"store_name": "隔离寄养门店", "store_address": "合成地址"}, actor=contenders, want=201)
    foreign_id = foreign["store_id"]
    foreign_staff = login("staff", "founder")
    get("getStaffBoarding", f"{STAFF_STAY}/{boarding}", foreign_staff, want=404, error="NOT_FOUND")
    get("getOwnBoarding", f"/customer/stores/{foreign_id}/boardings/{boarding}", customer, want=404, error="NOT_FOUND")

    b_pet = write("createOwnedPet", "/customer/pets", "multi-pet", {"pet_name": "寄养第二只", "pet_type": "dog"},
                  actor=customer, want=201)["pet_id"]
    # Booking links the owner pet to the original store pet. The future booking is a separate visit.
    write("createAppointment", CUSTOMER_APPOINTMENTS, "future-multi",
          {"appointment_type": "boarding", "requested_start_at": at(4, 10), "boarding_checkout_at": at(5, 10),
           "items": [{"pet_id": b_pet}]}, actor=customer, want=201)
    store_customer = get("getLocalCustomer", f"/staff/customers/{STORE}")
    local_b = next(p["pet_id"] for p in store_customer["pets"] if p["pet_name"] == "寄养第二只")

    a_input = entry("910001", start=at(-2, 3))
    b_input = entry(local_b, "120.00", start=at(-3, 7), expected=at(-1, 10))
    walk_in = {"customer_id": STORE, "items": [a_input, b_input]}
    invalid = {"customer_id": STORE, "items": [{**a_input, "boarding_admission_check_status": "abnormal"}]}
    write("createBoardingOrder", "/staff/boarding-orders", "abnormal-no-note", invalid, want=422, error="CHECK_REQUIRED")
    write("createBoardingOrder", "/staff/boarding-orders", "bad-null",
          {"customer_id": STORE, "items": [{**a_input, "boarding_location_label": None}]}, want=400, error="INVALID_REQUEST")
    multi = write("createBoardingOrder", "/staff/boarding-orders", "multi-admit", walk_in, want=201)
    order_id = multi["order"]["order_id"]
    by_pet = {}
    for stay in multi["boarding_ids"]:
        row = get("getStaffBoarding", f"{STAFF_STAY}/{stay}")
        by_pet[row["pet_id"]] = row
    first, second = by_pet["910001"], by_pet[local_b]
    a_id, b_id = first["boarding_id"], second["boarding_id"]
    write("createBoardingOrder", "/staff/boarding-orders", "another-admission", walk_in, want=409, error="STATE_CONFLICT")
    overstay = get("getStaffWorkbench", "/staff/workbench")["exception_and_due"]
    assert any(row["resource_id"] == b_id and row["kind"] == "boarding" for row in overstay)
    rates = {"row_version": second["row_version"], "order_amount_version": second["order_amount_version"],
             "item_original_unit_price": "125.00", "audit_reason": None}
    second = write("correctBoardingRate", f"{STAFF_STAY}/{b_id}/daily-rate", "rate", rates, method="PATCH", transport_patch=True)
    assert second["item_original_unit_price"] == "125.00"
    same_rate = {**rates, "row_version": second["row_version"], "order_amount_version": second["order_amount_version"]}
    no_change = write("correctBoardingRate", f"{STAFF_STAY}/{b_id}/daily-rate", "unchanged-rate", same_rate, method="PATCH")
    assert no_change == second

    # Verified media fixtures exercise scope and visibility without invoking the M4 uploader.
    med = sql("""
INSERT INTO private_media(scope_kind,scope_id,store_id,uploaded_by_user_id,uploaded_by_staff_id,upload_appid,media_purpose,
  object_key,media_state,declared_mime,declared_size,object_version,verified_sha256,issued_at,upload_expires_at,verified_at)
VALUES('store',910001,910001,910002,910001,'YOUR_STAFF_APPID','boarding_care','m22b-care-photo','verified',
  'image/jpeg',10,'v1',UNHEX(SHA2('m22b',256)),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 10 MINUTE,UTC_TIMESTAMP(3));
SELECT LAST_INSERT_ID()
""")
    care_path = f"{STAFF_STAY}/{b_id}/care-events"
    public = care(boarding_event_type="other", occurred_at=at(-2, 8), boarding_event_content="公开异常动态",
                  boarding_abnormal_handling_status="pending", notify_customer=True, boarding_event_media_refs=[med])
    concern = write("recordBoardingCare", care_path, "public-abnormal", public, want=201)
    assert write("recordBoardingCare", care_path, "public-abnormal", public, want=201) == concern
    secret = write("recordBoardingCare", care_path, "private-care",
                   care(occurred_at=at(-2, 9), boarding_event_visibility="store_internal",
                        boarding_event_content="内部绝不公开", notify_customer=True), want=201)
    quiet = write("recordBoardingCare", care_path, "public-no-notice",
                  care(occurred_at=at(-2, 10), boarding_event_content="可见但不提醒", notify_customer=False), want=201)
    customer_b = get("getOwnBoarding", f"{CUSTOMER_STAY}/{b_id}", customer)
    timeline = {row["boarding_event_id"]: row for row in customer_b["care_timeline"]}
    assert set(timeline) == {concern["boarding_event_id"], quiet["boarding_event_id"]}
    assert timeline[concern["boarding_event_id"]]["boarding_event_media_refs"] == [med]
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE event_type='boarding.care' AND subject_id IN ({secret['boarding_event_id']},{quiet['boarding_event_id']})") == "0"
    change = {k: public[k] for k in public}
    change.update(row_version=concern["row_version"], boarding_abnormal_handling_status="handled")
    write("editBoardingCare", f"{care_path}/{concern['boarding_event_id']}", "without-result", change, method="PUT",
          want=422, error="CHECK_REQUIRED")

    rate_before = get("getStaffBoarding", f"{STAFF_STAY}/{a_id}")
    batch_a = write("confirmBoardingCheckout", f"/staff/orders/{order_id}/boarding-checkouts", "batch-a",
                    {"order_amount_version": rate_before["order_amount_version"], "items": [checkout_item(rate_before, at(-1, 3))]},
                    want=201)
    assert batch_a["final_receivable_amount"] == "80.00" and batch_a["boarding_ids"] == [a_id]
    first = get("getStaffBoarding", f"{STAFF_STAY}/{a_id}")
    assert first["boarding_billable_nights"] == 1
    assert first["boarding_checkout_confirmed_at"]
    assert get("getStaffBoarding", f"{STAFF_STAY}/{b_id}")["boarding_status"] == "in_store"
    pending = get("listStaffBoarding", STAFF_STAY+"?view=pending_settlement")["items"]
    assert a_id in {item["boarding_id"] for item in pending}
    batch_url = f"/staff/orders/{order_id}/settlements/{batch_a['settlement_id']}"
    stale = {"order_amount_version": batch_a["order_amount_version"], "items": [checkout_item(first, at(-1, 3))]}
    held = write("holdSettlement", batch_url+"/hold", "batch-hold",
                 {"order_amount_version": batch_a["order_amount_version"], "audit_reason": None})
    repriced = write("adjustSettlementReceivable", batch_url+"/receivable", "batch-adjust",
                     {"order_amount_version": held["order_amount_version"], "final_receivable_amount": "75.00"},
                     method="PATCH")
    write("correctBoardingCheckoutTimes", batch_url+"/boarding-times", "stale-correction", stale,
          method="PATCH", want=409, error="VERSION_CONFLICT")
    monotonic = datetime.now(timezone.utc)
    confirmed_at = datetime.fromisoformat(first["boarding_checkout_confirmed_at"])
    while monotonic <= confirmed_at+timedelta(milliseconds=10):
        elapsed.sleep(.02)
        monotonic = datetime.now(timezone.utc)
    request = {"order_amount_version": repriced["order_amount_version"],
               "items": [checkout_item(first, monotonic.isoformat())], "audit_reason": None}
    corrected = write("correctBoardingCheckoutTimes", batch_url+"/boarding-times", "reprice-times", request,
                      method="PATCH", transport_patch=True)
    after = get("getStaffBoarding", f"{STAFF_STAY}/{a_id}")
    assert datetime.fromisoformat(after["actual_checkout_at"]) > confirmed_at
    assert after["boarding_checkout_confirmed_at"] == first["boarding_checkout_confirmed_at"]
    assert after["boarding_billable_nights"] >= 2
    assert corrected["original_receivable_amount"] == f"{after['boarding_billable_nights']*80}.00"
    assert corrected["manual_adjustment_amount"] == "-5.00"
    assert corrected["order_on_hold"] and corrected["order_held_at"] == held["order_held_at"]
    a_paid = purchase(order_id, corrected, "batch-a-paid", want=201)["settlement"]
    assert not a_paid["order_on_hold"] and a_paid["order_held_at"] == held["order_held_at"]
    assert a_paid["order_hold_released_at"]
    assert sql(f"SELECT order_status FROM consumption_order WHERE order_id={order_id}") == "open"
    original = get("getStaffOrder", f"/staff/orders/{order_id}")
    assert original["order"]["payment_status"] == "unpaid"
    assert original["order"]["paid_amount"] == corrected["final_receivable_amount"]
    assert get("getOwnBoarding", f"{CUSTOMER_STAY}/{a_id}", customer)["boarding_status"] == "completed"
    assert get("getOwnBoarding", f"{CUSTOMER_STAY}/{b_id}", customer)["boarding_status"] == "boarding"
    write("correctBoardingCheckoutTimes", batch_url+"/boarding-times", "paid-cannot-correct",
          {**request, "order_amount_version": a_paid["order_amount_version"]}, method="PATCH", want=409, error="STATE_CONFLICT")
    assert write("correctBoardingRate", f"{STAFF_STAY}/{b_id}/daily-rate", "unchanged-rate", same_rate,
                 method="PATCH") == no_change
    b_now = get("getStaffBoarding", f"{STAFF_STAY}/{b_id}")
    batch_b = write("confirmBoardingCheckout", f"/staff/orders/{order_id}/boarding-checkouts", "batch-b",
                    {"order_amount_version": b_now["order_amount_version"], "items": [checkout_item(b_now, at(-1, 3))]}, want=201)
    assert batch_b["boarding_ids"] == [b_id] and batch_b["final_receivable_amount"] == "250.00"
    assert sql(f"SELECT order_status FROM consumption_order WHERE order_id={order_id}") == "open"
    purchase(order_id, batch_b, "batch-b-paid", want=201)
    assert sql(f"SELECT order_status FROM consumption_order WHERE order_id={order_id}") == "completed"
    assert sql(f"SELECT COUNT(*) FROM payment_record WHERE order_id={order_id}") == "2"

    # At 03:00 check-in excludes that cutoff; a same-day checkout is a legitimate zero-night batch.
    zero = write("createBoardingOrder", "/staff/boarding-orders", "zero-admit",
                 {"customer_id": STORE, "items": [entry("910001", start=at(-1, 3))]}, want=201)
    z_id = zero["boarding_ids"][0]
    z_stay = get("getStaffBoarding", f"{STAFF_STAY}/{z_id}")
    z_order = zero["order"]["order_id"]
    z_batch = write("confirmBoardingCheckout", f"/staff/orders/{z_order}/boarding-checkouts", "zero-confirm",
                    {"order_amount_version": z_stay["order_amount_version"], "items": [checkout_item(z_stay, at(-1, 7))]},
                    want=201)
    assert z_batch["final_receivable_amount"] == "0.00"
    assert get("getStaffBoarding", f"{STAFF_STAY}/{z_id}")["boarding_billable_nights"] == 0
    purchase(z_order, z_batch, "zero-no-fake-payment", want=400, error="INVALID_REQUEST")
    assert sql(f"SELECT COUNT(*) FROM payment_record WHERE order_id={z_order}") == "0"

    # Cover real appointment, service, boarding and ledger Outbox projections.
    checks = {part: {"result": "no_obvious_issue"} for part in ("skin", "ears", "eyes", "mouth", "nails", "coat")}
    service_order = write("createQuickServiceOrder", "/staff/service-orders", "wash",
                          {"customer_id": STORE, "entry_kind": "member", "items": [{"pet_id": "910001",
                            "service_item_id": "910001", "item_original_unit_price": "50.00",
                            "pre_service_check_items": {"check_kind": "wash_groom", **checks}}]}, want=201)
    service = service_order["service_record_ids"][0]
    svc = f"/staff/service-records/{service}"
    done = write("completeService", svc+"/complete", "wash-complete",
                 {"service_record_version": "1", "post_service_has_new_abnormality": False})
    edit = write("editServiceResult", svc+"/result", "wash-edit",
                 {"service_record_version": done["service_record_version"], "service_summary": "更正说明"},
                 method="PATCH")
    reopened = write("reopenService", svc+"/reopen", "wash-reopen",
                     {"service_record_version": edit["service_record_version"]})
    write("interruptService", svc+"/interrupt", "wash-interrupt",
          {"service_record_version": reopened["service_record_version"], "audit_reason": None})
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE subject_id={service} AND event_type IN ('service.interrupt','service.edit_result')") == "0"

    def inbox(path=f"/messages?store_id={STORE}", actor=customer):
        return get("listOwnMessages", path, actor)

    expected = {"appointment.create", "appointment.confirm", "boarding.check_in", "boarding.care",
                "boarding.check_out", "payment.initial", "service.start", "service.complete"}
    for _ in range(48):
        rows = inbox(f"/messages?store_id={STORE}&limit=50")["items"]
        if expected <= {item["message_type"] for item in rows}:
            break
        elapsed.sleep(.25)
    else:
        raise AssertionError(("missing projected messages", expected - {item["message_type"] for item in rows}))
    public_messages = [item for item in rows if item["message_type"] == "boarding.care"]
    assert len(public_messages) == 1 and public_messages[0]["message_priority"] == "important"
    message = public_messages[0]


    delivered = sql(f"SELECT outbox_event_id FROM in_app_message WHERE message_id={message['message_id']}")
    sql(f"UPDATE outbox_event SET delivery_state='pending',next_attempt_at=UTC_TIMESTAMP(3) WHERE outbox_event_id={delivered}")
    for _ in range(48):
        if sql(f"SELECT delivery_state FROM outbox_event WHERE outbox_event_id={delivered}") == "delivered":
            break
        elapsed.sleep(.25)
    else:
        raise AssertionError("outbox replay did not finish")
    assert sql(f"SELECT COUNT(*) FROM in_app_message WHERE outbox_event_id={delivered}") == "1"
    for scope in (foreign_id, None):
        route = f"/messages/{message['message_id']}/read" + (f"?store_id={scope}" if scope else "")
        write("readOwnMessage", route, "wrong-store", actor=customer, want=404, error="NOT_FOUND")
    route = f"/messages/{message['message_id']}/read?store_id={STORE}"
    write("readOwnMessage", route, "wrong-user", actor=outsider, want=404, error="NOT_FOUND")
    write("readOwnMessage", route, "wrong-staff", actor=foreign_staff, want=404, error="NOT_FOUND")
    before_read = inbox(f"/messages?store_id={STORE}&unread_only=true&message_priority=important&limit=50")["items"]
    assert message["message_id"] in {item["message_id"] for item in before_read}
    assert write("readOwnMessage", route, "same-read", actor=customer) == {"acknowledged": True}
    assert write("readOwnMessage", route, "same-read", actor=customer) == {"acknowledged": True}
    assert message["message_id"] not in {item["message_id"] for item in
        inbox(f"/messages?store_id={STORE}&unread_only=true&message_priority=important&limit=50")["items"]}
    before_handle = get("getStaffBoarding", f"{STAFF_STAY}/{b_id}")
    original_event = next(item for item in before_handle["care_timeline"] if item["boarding_event_id"] == concern["boarding_event_id"])
    assert original_event["boarding_abnormal_handling_status"] == "pending"
    assert any(row["resource_id"] == b_id and row["kind"] == "boarding" for row in
               get("getStaffWorkbench", "/staff/workbench")["exception_and_due"])
    change.update(row_version=original_event["row_version"], boarding_abnormal_handling_result="照护情况已核对")
    done_event = write("editBoardingCare", f"{care_path}/{concern['boarding_event_id']}", "handled", change, method="PUT")
    assert done_event["boarding_abnormal_handling_status"] == "handled"
    current_edit = {**change, "row_version": done_event["row_version"]}
    no_change_care = write("editBoardingCare", f"{care_path}/{concern['boarding_event_id']}", "noop-care",
                           current_edit, method="PUT")
    assert no_change_care == done_event
    hidden = {**current_edit, "boarding_event_visibility": "store_internal"}
    write("editBoardingCare", f"{care_path}/{concern['boarding_event_id']}", "hide-care", hidden, method="PUT")
    assert write("editBoardingCare", f"{care_path}/{concern['boarding_event_id']}", "noop-care",
                 current_edit, method="PUT") == no_change_care
    assert message["message_id"] not in {item["message_id"] for item in inbox(f"/messages?store_id={STORE}&limit=50")["items"]}
    write("readOwnMessage", route, "same-read", actor=customer, want=404, error="NOT_FOUND")
    assert all(row["resource_id"] != b_id for row in get("getStaffWorkbench", "/staff/workbench")["exception_and_due"]
               if row["kind"] == "boarding")
    assert "staff.appointment.create" in {item["message_type"] for item in
                inbox(f"/messages?store_id={STORE}&limit=50", employee)["items"]}
    assert inbox("/messages", customer)["items"] == []
    assert inbox(f"/messages?store_id={foreign_id}", customer)["items"] == []
    assert len(inbox(f"/messages?store_id={STORE}&limit=1")["items"]) == 1
    page = inbox(f"/messages?store_id={STORE}&limit=1")
    assert page["next_cursor"]
    assert inbox(f"/messages?store_id={STORE}&limit=1&cursor={page['next_cursor']}")["items"][0]["message_id"] != page["items"][0]["message_id"]
    get("listOwnMessages", f"/messages?store_id={foreign_id}&limit=1&cursor={page['next_cursor']}", customer,
        want=400, error="INVALID_REQUEST")
    print("PASS M2.2-B split batches, both 03:00 boundaries, unpaid time correction, hold, and paid immutability", flush=True)
    print("PASS M2.2-B in-app projection, internal care privacy, acknowledgement replay, abnormal resolution and scoped inbox", flush=True)
    assert BOARDING_OPERATIONS <= seen, BOARDING_OPERATIONS - seen



if __name__ == "__main__":
    main(exercise, "verify_m2_2_b_clients.cjs")
