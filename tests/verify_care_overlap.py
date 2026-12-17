"""SVC-02: guard both representations of one live care item. Fresh synthetic K2 database only."""
from datetime import datetime, timedelta

from verify_k2 import main
from verify_m2_2_a import CHECKS, CHINA
from verify_m3_1_b import CONFLICT, OWN, Shop, choice, race


CARE = {"check_kind": "independent_care", "general": {"result": "no_obvious_issue"}}


def exercise(base, sql):
    if not __debug__ or not base.startswith("http://127.0.0.1:") or not base.endswith("/api/v1"):
        raise RuntimeError("only the isolated K2 fixture can run this scenario")
    assert sql("SELECT COUNT(*) FROM consumption_order") == "0"
    shop = Shop(base, sql)
    clerk, _ = shop.staff()

    def care(name):
        return shop.write("createServiceItem", "/owner/service-items", "item-" + name, {
            "business_item_category": "other", "service_item_name": name, "reference_price": "15.00",
        }, want=201)["service_item_id"]

    item, other = care("Care A"), care("Care B")
    guest = shop.write("createLocalCustomer", "/staff/customers", "guest", {
        "customer_name": "合成顾客", "customer_contact_wechat": "fixture-svc02-only",
    }, want=201)["customer_id"]

    def pet(key):
        return shop.write("createLocalPet", f"/staff/customers/{guest}/pets", "pet-" + key, {
            "pet_name": "同名", "pet_type": "dog", "pet_breed": "不详",
        }, actor=clerk, want=201)["pet_id"]

    def quick(key, pets, project=item, *, customer=guest, actor=clerk, failure=None):
        wash = project in ("910001", "910002")
        return shop.write("createQuickServiceOrder", "/staff/service-orders", "quick-" + key, {
            "customer_id": customer, "entry_kind": "member", "items": [
                {"pet_id": p, "service_item_id": project, "item_original_unit_price": "50.00" if wash else "17.00",
                 "pre_service_check_items": CHECKS if wash else CARE} for p in pets],
        }, want=201, failure=failure, actor=actor)

    def service(order):
        sid, = order["service_record_ids"]
        return "/staff/service-records/" + sid

    def add(key, order, *, failure=None):
        return shop.write("addCareToWash", service(order) + "/care-items", "care-" + key, {
            "service_item_id": item, "item_original_unit_price": "15.00",
            "order_amount_version": order["order_amount_version"],
        }, failure=failure)

    def step(order, action, key, *, failure=None, **fields):
        path = service(order)
        version = shop.get("getStaffService", path)["service_record_version"]
        if action == "complete":
            fields["post_service_has_new_abnormality"] = False
        return shop.write(action + "Service", path + "/" + action, action + "-" + key,
                          {"service_record_version": version, **fields}, failure=failure)

    def totals():
        return tuple(int(sql("SELECT COUNT(*) FROM " + table)) for table in
                     ("consumption_order", "service_record", "consumption_order_item", "order_settlement",
                      "payment_record", "outbox_event", "audit_log", "idempotency_record"))

    # One pet's add-on must not create another service. Reject the entire mixed batch.
    a, b = pet("a"), pet("b")
    wash = quick("wash-a", [a], "910001")
    added = add("a", wash)
    assert add("a", wash) == added
    assert len(added["items"]) == 2 and added["service_record_ids"] == wash["service_record_ids"]
    assert added["settlements"][0]["final_receivable_amount"] == "65.00"
    before = totals()
    quick("both", [b, a], failure=CONFLICT)
    quick("different-price", [a], actor=shop.owner, failure=CONFLICT)
    assert totals() == before
    assert shop.get("getStaffService", service(wash))["pre_service_check_items"] == CHECKS
    assert quick("other-pet", [b])["order"]["order_type"] == "independent_care"
    assert quick("other-item", [a], other)["order"]["order_type"] == "independent_care"

    # A finished wash allows a new independent visit. Only simultaneous workflows conflict.
    step(wash, "complete", "a")
    solo = quick("after-end", [a])
    before = totals()
    step(wash, "reopen", "while-solo", failure=CONFLICT)
    assert totals() == before
    step(solo, "complete", "solo")
    step(wash, "reopen", "later")
    step(solo, "reopen", "while-wash", failure=CONFLICT)
    step(wash, "interrupt", "end")
    assert step(solo, "reopen", "later-solo")["service_internal_status"] == "in_progress"
    assert shop.get("getStaffService", service(wash))["service_internal_status"] == "interrupted"

    # Reverse direction: an active independent service cannot be billed again in another workflow.
    pending = quick("separate", [a], "910001")
    before = totals()
    add("reverse", pending, failure=CONFLICT)
    assert totals() == before
    step(solo, "interrupt", "end-solo")
    assert len(add("reverse-after", pending)["items"]) == 2
    print("PASS SVC-02 both directions, per-pet + item scope, rejection rollback, terminal and reopened visits")

    # Starting an appointment with a previously entered add-on is another path into in_progress.
    when = (datetime.now(CHINA) + timedelta(days=2)).replace(hour=11, minute=0, second=0, microsecond=0)
    booked = shop.write("createAppointment", OWN + "/appointments", "booking", {
        "appointment_type": "wash", "requested_start_at": when.isoformat(),
        "items": [{"pet_id": "910001", "service_item_id": "910001"}],
    }, actor=shop.customer, want=201)
    path = "/staff/appointments/" + booked["appointment_id"]
    confirmed = shop.write("confirmAppointment", path + "/confirm", "confirm",
                           {"appointment_version": booked["appointment_version"]})
    converted = shop.write("convertAppointment", path + "/convert", "convert",
                           {"appointment_version": confirmed["appointment_version"]}, want=201)
    add("before-start", converted)
    visit = shop.get("getStaffAppointment", path)
    live = quick("unrelated-visit", ["910001"], customer="910001")
    fields = {"pre_service_check_items": CHECKS, "appointment_version": visit["appointment_version"]}
    before = totals()
    step(converted, "start", "stale", failure=CONFLICT, **fields)
    assert totals() == before
    assert shop.get("getStaffAppointment", path) == visit
    assert shop.get("getStaffService", service(converted))["service_internal_status"] == "not_started"
    step(live, "complete", "other")
    assert step(converted, "start", "actual", **fields)["service_internal_status"] == "in_progress"
    print("PASS SVC-02 pre-added appointment cannot start concurrently, no visit or evidence lost")

    # Different operators and command keys, same active pet and same care. Check SQL, not just status.
    for index in range(4):
        tag = f"race-{index}"
        p = pet(tag)
        order = quick(tag, [p], "910001" if index % 2 == 0 else "910002", actor=shop.owner)

        def attach():
            return add(tag, order)

        def separate():
            return quick(tag + "-solo", [p])

        joined, independent = race(lambda: choice(attach, [CONFLICT]), lambda: choice(separate, [CONFLICT]))
        assert joined[0] != independent[0], (joined[0], independent[0])
        before = totals()
        if joined[0]:
            assert attach() == joined[1]
            quick(tag + "-solo", [p], failure=CONFLICT)
        else:
            assert separate() == independent[1]
            add(tag, order, failure=CONFLICT)
        assert totals() == before
        assert sql(f"SELECT COUNT(*) FROM consumption_order_item WHERE store_id=910001 AND store_pet_id={int(p)}"
                   f" AND service_item_id={int(item)}") == "1"
        assert int(sql(f"SELECT COUNT(*) FROM service_record WHERE store_id=910001 AND store_pet_id={int(p)}"
                       " AND service_internal_status='in_progress'")) == (1 if joined[0] else 2)
        current = shop.get("getStaffOrder", "/staff/orders/" + order["order"]["order_id"])
        assert current["settlements"][0]["final_receivable_amount"] == ("65.00" if joined[0] else "50.00")
    assert sql("SELECT COUNT(*) FROM payment_record") == "0"
    print("PASS SVC-02 four concurrent add-on versus standalone races; only one billed item per pet, replay stable")


if __name__ == "__main__":
    main(exercise, None)
