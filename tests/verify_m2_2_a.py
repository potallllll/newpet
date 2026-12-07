"""M2.2-A HTTP and database acceptance against isolated MySQL and Redis."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from verify_k2 import http_client, main

CHINA = timezone(timedelta(hours=8))
PARTS = ("skin", "ears", "eyes", "mouth", "nails", "coat")
CHECKS = {"check_kind": "wash_groom", **{part: {"result": "no_obvious_issue"} for part in PARTS}}
OPERATIONS = set("""
listStaffServices createQuickServiceOrder addCareToWash editServiceResult cancelService interruptService
reopenService acknowledgeOwnService listStaffOrders listStaffHolds adjustSettlementReceivable
holdSettlement releaseSettlementHold recordHoldContact
""".split())


def exercise(base, sql):
    seen = set()
    api = http_client(base, seen)

    def login(audience, name):
        state = api("exchangeWeChat", "POST", "/auth/wechat/exchange", audience=audience,
                    body={"wx_login_code": "local-" + name})
        if state["state"] == "mobile_required":
            state = api("verifyWeChatPhone", "POST", "/auth/wechat/phone", audience=audience,
                        token=state["challenge_token"], body={"wx_phone_code": f"local-{name}-phone"})
        return {"audience": audience, "token": state["access_token"]}

    owner = login("staff", "owner")
    customer = login("customer", "customer")
    another_customer = login("customer", "new")
    outsider = login("staff", "founder")

    def post(op, path, actor, key, body, **kwargs):
        return api(op, "POST", path, **actor, key="m22a-" + key, body=body, **kwargs)

    def get(op, path, actor=owner, **kwargs):
        return api(op, "GET", path, **actor, **kwargs)

    other_store = post("registerOwnerStore", "/owner/store", outsider, "other-shop",
                       {"store_name": "隔离测试门店", "store_address": "合成地址"}, want=201)["store_id"]
    outsider = login("staff", "founder")
    care = post("createServiceItem", "/owner/service-items", owner, "care-item",
                {"business_item_category": "other", "service_item_name": "护理加项",
                 "reference_price": "15.00"}, want=201)["service_item_id"]
    guest = post("createLocalCustomer", "/staff/customers", owner, "guest",
                 {"customer_name": "临时顾客", "customer_contact_wechat": "synthetic-only"}, want=201)
    guest_id = guest["customer_id"]
    new_pet = post("createLocalPet", f"/staff/customers/{guest_id}/pets", owner, "guest-pet",
                   {"pet_name": "到店宠物", "pet_type": "dog", "pet_breed": "不详"}, want=201)["pet_id"]

    def entry(pet, item="910001", price="50.00", checks=CHECKS):
        return {"pet_id": pet, "service_item_id": item, "item_original_unit_price": price,
                "pre_service_check_items": checks}

    zero = post("createQuickServiceOrder", "/staff/service-orders", owner, "zero-quick",
                {"customer_id": guest_id, "entry_kind": "temporary",
                 "items": [entry(new_pet, care, "0.00", {"check_kind": "independent_care",
                                                         "general": {"result": "no_obvious_issue"}})]}, want=201)
    assert zero["order"]["order_type"] == "independent_care"
    assert zero["settlements"][0]["settlement_status"] == "pending"
    assert zero["settlements"][0]["final_receivable_amount"] == "0.00"

    quick_path = "/staff/service-orders"
    payload = {"customer_id": "910001", "entry_kind": "member", "items": [entry("910001")]}
    for field in ("match_token", "different_visit_confirmed"):
        post("createQuickServiceOrder", quick_path, owner, "null-" + field,
             {**payload, field: None}, want=400, error="INVALID_REQUEST")
    post("createQuickServiceOrder", quick_path, owner, "null-precheck",
         {**payload, "items": [entry("910001", checks=None)]}, want=400, error="INVALID_REQUEST")
    post("createQuickServiceOrder", quick_path, owner, "wrong-customer-pet",
         {**payload, "items": [entry(new_pet)]}, want=404, error="NOT_FOUND")
    barrier = Barrier(2)

    def concurrent_quick(_):
        barrier.wait(timeout=10)
        return post("createQuickServiceOrder", quick_path, owner, "quick-race", payload, want=201)

    with ThreadPoolExecutor(2) as pool:
        quick, replay = list(pool.map(concurrent_quick, range(2)))
    assert quick == replay
    order_id = quick["order"]["order_id"]
    service = quick["service_record_ids"][0]
    settlement = quick["settlements"][0]["settlement_id"]
    service_path = f"/staff/service-records/{service}"
    order_path = f"/staff/orders/{order_id}"
    settlement_path = f"{order_path}/settlements/{settlement}"
    own_path = f"/customer/stores/910001/service-records/{service}"
    own_order_path = f"/customer/stores/910001/orders/{order_id}"

    def own_links(headers):
        assert headers.get("Link") == f'</api/v1{own_path}>; rel="related"'

    def no_links(headers):
        assert headers.get("Link") is None

    own_order = get("getOwnOrder", own_order_path, customer, inspect_headers=own_links)
    assert set(own_order) == {"order", "items", "settlements"}
    get("getOwnOrder", own_order_path, another_customer, want=404, error="NOT_FOUND", inspect_headers=no_links)
    get("getOwnOrder", f"/customer/stores/{other_store}/orders/{order_id}", customer, want=404,
        error="NOT_FOUND", inspect_headers=no_links)
    assert get("getStaffService", service_path)["service_internal_status"] == "in_progress"
    assert int(sql(f"SELECT COUNT(*) FROM outbox_event WHERE event_type='service.start' AND subject_id={service}")) == 1
    assert get("listStaffServices", "/staff/service-records?view=in_progress&service_type=wash")["items"][0]["service_record_id"] == service

    def amount(version, value, label, via_post=False):
        return api("adjustSettlementReceivable", "PATCH", settlement_path + "/receivable", **owner,
                   key="m22a-" + label, transport_patch=via_post, body={
                       "order_amount_version": version, "final_receivable_amount": value,
                       "manual_adjustment_reason": "   "})

    priced = amount(quick["order_amount_version"], "45.00", "adjust-before-addon", True)
    assert priced["original_receivable_amount"] == "50.00"
    assert priced["manual_adjustment_amount"] == "-5.00"
    added = post("addCareToWash", service_path + "/care-items", owner, "addon",
                 {"order_amount_version": priced["order_amount_version"], "service_item_id": care,
                  "item_original_unit_price": "15.00"})
    assert added["service_record_ids"] == [service]
    assert len(added["items"]) == 2
    assert added["settlements"][0]["original_receivable_amount"] == "65.00"
    assert added["settlements"][0]["final_receivable_amount"] == "60.00"
    assert added["settlements"][0]["manual_adjustment_amount"] == "-5.00"

    def complete(service_id, key, summary="已完成"):
        path = f"/staff/service-records/{service_id}"
        info = get("getStaffService", path)
        return post("completeService", path + "/complete", owner, key,
                    {"service_record_version": info["service_record_version"],
                     "post_service_has_new_abnormality": False, "service_summary": summary})

    finished = complete(service, "finish-quick")
    owned = get("getOwnService", own_path, customer)
    post("acknowledgeOwnService", own_path + "/viewed", customer, "view-1",
         {"service_result_version": owned["service_result_version"]})
    assert sql(f"SELECT viewed_result_revision FROM service_record WHERE service_record_id={service}") == "1"
    post("acknowledgeOwnService", f"/customer/stores/{other_store}/service-records/{service}/viewed",
         customer, "other-store-view", {"service_result_version": "1"}, want=404, error="NOT_FOUND")
    post("acknowledgeOwnService", own_path + "/viewed", another_customer, "other-person-view",
         {"service_result_version": "1"}, want=404, error="NOT_FOUND")

    changed = api("editServiceResult", "PATCH", service_path + "/result", **owner, transport_patch=True,
                  key="m22a-edit-result", body={"service_record_version": finished["service_record_version"],
                                               "service_summary": "更新普通说明", "audit_reason": None})
    assert get("getOwnService", own_path, customer)["service_summary"] == "更新普通说明"
    assert sql(f"SELECT CONCAT(result_revision,':',viewed_result_revision) FROM service_record WHERE service_record_id={service}") == "1:1"
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE subject_id={service} AND event_type='service.complete'") == "1"
    api("editServiceResult", "PATCH", service_path + "/result", **owner, key="m22a-null-edit",
        body={"service_record_version": changed["service_record_version"], "media": None},
        want=400, error="INVALID_REQUEST")
    sql("""
INSERT INTO private_media(scope_kind,scope_id,store_id,uploaded_by_user_id,uploaded_by_staff_id,upload_appid,media_purpose,
  object_key,media_state,declared_mime,declared_size,object_version,verified_sha256,issued_at,upload_expires_at,verified_at)
SELECT 'store',910001,910001,910002,910001,'YOUR_STAFF_APPID','service_photo',
  CONCAT('m22-photo-',n),'verified','image/jpeg',10,'v1',UNHEX(SHA2('test',256)),
  UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 10 MINUTE,UTC_TIMESTAMP(3)
FROM (SELECT 1 n UNION ALL SELECT 2 UNION ALL SELECT 3) rows_for_media
""")
    photo_ids = sql("SELECT private_media_id FROM private_media ORDER BY private_media_id").splitlines()
    before_photo = {"comparison_group": "skin", "media_stage": "before", "media_asset_ref": photo_ids[0]}
    after_photo = {"comparison_group": "skin", "media_stage": "after", "media_asset_ref": photo_ids[1]}
    changed = api("editServiceResult", "PATCH", service_path + "/result", **owner, key="m22a-add-photos",
                  body={"service_record_version": changed["service_record_version"], "media": [before_photo, after_photo]})
    newest = {**after_photo, "media_asset_ref": photo_ids[2]}
    changed = api("editServiceResult", "PATCH", service_path + "/result", **owner, key="m22a-replace-one",
                  body={"service_record_version": changed["service_record_version"], "media": [newest]})
    assert changed["media"] == [newest, before_photo]
    assert sql(f"SELECT COUNT(*) FROM private_media_attachment WHERE resource_id={service} AND detached_at IS NOT NULL") == "1"
    assert get("getOwnService", own_path, customer)["media"] == [newest, before_photo]
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE subject_id={service} AND event_type='service.complete'") == "1"
    unknown = api("editServiceResult", "PATCH", service_path + "/result", **outsider, key="m22a-other-shop",
                  body={"service_record_version": "1"}, want=404, error="NOT_FOUND")
    missing = api("editServiceResult", "PATCH", "/staff/service-records/99999/result", **outsider,
                  key="m22a-not-found", body={"service_record_version": "1"}, want=404, error="NOT_FOUND")
    assert {k: v for k, v in unknown.items() if k != "request_id"} == {k: v for k, v in missing.items() if k != "request_id"}

    reopened = post("reopenService", service_path + "/reopen", owner, "reopen",
                    {"service_record_version": changed["service_record_version"], "audit_reason": ""})
    assert reopened["service_internal_status"] == "in_progress"
    in_progress = get("getOwnService", own_path, customer)
    assert in_progress["service_result_version"] is None and in_progress["service_summary"] is None
    assert in_progress["media"] == [before_photo]

    def payment(path, label, expected, amount_version, **kwargs):
        return post("recordInitialPayment", path + "/payments", owner, label,
                    {"order_amount_version": amount_version, "final_receivable_amount": expected,
                     "payment_splits": [{"payment_method": "cash", "payment_amount": expected}],
                     "payment_occurred_at": (datetime.now(timezone.utc) - timedelta(seconds=4)).isoformat()},
                    **kwargs)

    payment(settlement_path, "reopen-blocks", "60.00", reopened["order_amount_version"],
            want=409, error="STATE_CONFLICT")
    complete(service, "finish-after-reopen")
    owned = get("getOwnService", own_path, customer)
    assert owned["service_result_version"] == "2"
    post("acknowledgeOwnService", own_path + "/viewed", customer, "stale-view",
         {"service_result_version": "1"}, want=409, error="VERSION_CONFLICT")

    due = get("getStaffSettlement", settlement_path)
    post("holdSettlement", settlement_path + "/hold", owner, "hold-null-version",
         {"order_amount_version": None}, want=400, error="INVALID_REQUEST")
    held = post("holdSettlement", settlement_path + "/hold", owner, "hold",
                {"order_amount_version": due["order_amount_version"], "audit_reason": "  "})
    assert held["order_on_hold"] and held["order_held_at"]
    assert get("listStaffHolds", "/staff/holds?hold_state=open")["items"][0]["settlement_id"] == settlement
    contact = post("recordHoldContact", settlement_path + "/hold-contact", owner, "contact",
                   {"order_amount_version": held["order_amount_version"], "order_collection_note": "店内沟通测试"})
    assert contact["order_on_hold"] and "order_collection_note" not in contact
    assert sql(f"SELECT COUNT(*) FROM audit_log WHERE action_key='settlement.hold_contact' AND object_id={settlement}") == "1"
    released = post("releaseSettlementHold", settlement_path + "/release-hold", owner, "release",
                    {"order_amount_version": contact["order_amount_version"], "audit_reason": None})
    assert not released["order_on_hold"] and released["order_held_at"] == held["order_held_at"]
    assert released["order_hold_released_at"] and released["settlement_status"] == "pending"
    assert get("listStaffHolds", "/staff/holds?hold_state=released")["items"][0]["settlement_id"] == settlement
    adjusted = amount(released["order_amount_version"], "55.00", "adjust-due")
    assert adjusted["manual_adjustment_amount"] == "-10.00"
    held_again = post("holdSettlement", settlement_path + "/hold", owner, "rehold",
                      {"order_amount_version": adjusted["order_amount_version"]})
    paid = payment(settlement_path, "collect-held", "55.00", held_again["order_amount_version"], want=201)["settlement"]
    assert paid["settlement_status"] == "paid" and not paid["order_on_hold"]
    assert paid["order_held_at"] == held_again["order_held_at"] and paid["order_hold_released_at"]
    assert get("listStaffOrders", "/staff/orders?payment_status=paid&limit=1")["items"][0]["order"]["order_id"] == order_id
    assert get("listStaffServices", "/staff/service-records?view=history&payment_status=paid")["items"][0]["service_record_id"] == service
    print("PASS quick order idempotency, add-on reprice, R09-01, result edit/ack, reopen, hold/contact/release/paid", flush=True)

    appointment_path = "/customer/stores/910001/appointments"
    pets = [{"pet_id": "910001", "service_item_id": "910001"}]
    for index in (2, 3):
        pet = post("createOwnedPet", "/customer/pets", customer, f"owned-{index}",
                   {"pet_name": f"服务宠物{index}", "pet_type": "dog", "pet_breed": "不详"}, want=201)
        pets.append({"pet_id": pet["pet_id"], "service_item_id": "910001"})

    def convert(label, items, offset=3):
        when = (datetime.now(CHINA) + timedelta(days=offset)).replace(hour=10, minute=13, second=0, microsecond=0)
        booked = post("createAppointment", appointment_path, customer, label + "-book",
                      {"appointment_type": "wash", "requested_start_at": when.isoformat(),
                       "items": items}, want=201)
        path = "/staff/appointments/" + booked["appointment_id"]
        confirmed = post("confirmAppointment", path + "/confirm", owner, label + "-confirm",
                         {"appointment_version": booked["appointment_version"]})
        order = post("convertAppointment", path + "/convert", owner, label + "-convert",
                     {"appointment_version": confirmed["appointment_version"]}, want=201)
        return path, order

    def start(service_id, visit_path, label):
        visit = get("getStaffAppointment", visit_path)
        info = get("getStaffService", f"/staff/service-records/{service_id}")
        return post("startService", f"/staff/service-records/{service_id}/start", owner, label,
                    {"service_record_version": info["service_record_version"],
                     "appointment_version": visit["appointment_version"], "pre_service_check_items": CHECKS})

    visit, mixed = convert("mixed", pets)
    first, second, third = mixed["service_record_ids"]
    start(first, visit, "start-completed")
    start(second, visit, "start-interrupted")
    complete(first, "complete-mixed")
    ended = post("interruptService", f"/staff/service-records/{second}/interrupt", owner, "interrupt",
                 {"service_record_version": "2", "audit_reason": None})
    assert ended["service_internal_status"] == "interrupted" and ended["service_completed_at"] is None
    post("cancelService", f"/staff/service-records/{third}/cancel", owner, "cancel-third",
         {"service_record_version": "1", "audit_reason": " "})
    mixed_order = mixed["order"]["order_id"]
    mixed_settlement = mixed["settlements"][0]["settlement_id"]
    mixed_path = f"/staff/orders/{mixed_order}/settlements/{mixed_settlement}"
    mixed_due = get("getStaffSettlement", mixed_path)
    assert mixed_due["final_receivable_amount"] is None
    payment(mixed_path, "fees-not-confirmed", "110.00", mixed_due["order_amount_version"],
            want=409, error="RECEIVABLE_AMOUNT_CONFLICT")
    mixed_final = api("adjustSettlementReceivable", "PATCH", mixed_path + "/receivable", **owner,
                      key="m22a-adjust-mixed", body={"order_amount_version": mixed_due["order_amount_version"],
                                                    "final_receivable_amount": "110.00"})
    payment(mixed_path, "collect-mixed", "110.00", mixed_final["order_amount_version"], want=201)
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE subject_id={second} AND event_type='service.interrupt'") == "0"
    _, cancelled = convert("all-cancel", pets[:2], 4)
    for service_id in cancelled["service_record_ids"]:
        post("cancelService", f"/staff/service-records/{service_id}/cancel", owner, "end-" + service_id,
             {"service_record_version": "1"})
    cancelled_id = cancelled["order"]["order_id"]
    closed = get("getStaffOrder", f"/staff/orders/{cancelled_id}")
    assert closed["order"]["customer_visible_status"] == "cancelled"
    assert closed["settlements"][0]["settlement_status"] == "cancelled"
    assert closed["settlements"][0]["final_receivable_amount"] == "0.00"
    assert sql(f"SELECT COUNT(*) FROM payment_record WHERE order_id={cancelled_id}") == "0"
    today_visit, today_order = convert("same-visit", pets[:1], 5)
    sql(f"UPDATE appointment SET confirmed_start_at=UTC_TIMESTAMP(3) WHERE appointment_id={today_visit.rsplit('/', 1)[-1]}")
    match = api("matchQuickOrderAppointment", "POST", "/staff/appointments/match", **owner,
                body={"customer_id": "910001", "pet_ids": ["910001"], "arrival_at": datetime.now(CHINA).isoformat()})
    assert match["match_token"]
    post("createQuickServiceOrder", quick_path, owner, "match-without-confirm", payload,
         want=409, error="STATE_CONFLICT")
    extra = post("createQuickServiceOrder", quick_path, owner, "separate-visit",
                 {**payload, "match_token": match["match_token"], "different_visit_confirmed": True}, want=201)
    assert extra["order"]["order_id"] != today_order["order"]["order_id"]
    assert OPERATIONS <= seen, OPERATIONS - seen
    print("PASS M2.2-A 14/14 operations, mixed terminal settlement, all-cancel, cross-store/person 404 and scoped order links", flush=True)


if __name__ == "__main__":
    main(exercise, "verify_m2_2_a_clients.cjs")
