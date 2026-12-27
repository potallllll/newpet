"""E2: real local HTTP + MySQL/Redis; SQL only for isolated test fixtures and fact verification."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess

from verify_k2 import main
from verify_m3_1_b import Shop, STORE, ABSENT, MISSING, CONFLICT, VERSION, INVALID, line, order_id, problem, race, choice, eventually
from verify_m3_2_d_posting import LOCAL

ROOT = Path(__file__).resolve().parents[1]
CUST = "/customer/stores/" + STORE
ORD = "/staff/orders/"
PROD = "/staff/product-orders/"


def fresh(delta=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=delta)).isoformat(timespec="milliseconds")


def exercise(base, sql):
    shop = Shop(base, sql)
    stranger = shop.login("customer", "new")
    other_store, other_staff = shop.other()
    snack = shop.create_sku("e2-food", 32)["sku_id"]
    regular = shop.create_sku("e2-normal", 8)["sku_id"]
    disabled = shop.create_sku("e2-disabled", 4, enabled=False)["sku_id"]
    depleted = shop.create_sku("e2-depleted")["sku_id"]
    sql(f"UPDATE product_sku SET boarding_feed_enabled=TRUE WHERE sku_id IN ({int(snack)},"
        f"{int(depleted)},{int(disabled)})")  # isolated catalog fixture, no synthetic money or sale

    def extra_pet(name):
        body = {"pet_name": name, "pet_type": "cat", "pet_breed":"Fixture"}
        customer_pet = shop.write("createOwnedPet", "/customer/pets", "e2-owner-" + name,
                                  body, actor=shop.customer, want=201)["pet_id"]
        store_pet = shop.write("createLocalPet", f"/staff/customers/{STORE}/pets", "e2-store-" + name,
                               body, want=201)["pet_id"]
        # Fixture for an already established, verified customer/pet association.
        sql(f"""UPDATE store_pet p JOIN store_customer c ON c.store_id=p.store_id AND c.customer_id=p.customer_id
SET p.owner_pet_id={int(customer_pet)},p.owner_platform_user_id=c.platform_user_id WHERE p.store_pet_id={int(store_pet)}""")
        return store_pet

    pet2, pet3 = extra_pet("E2B"), extra_pet("E2C")
    admissions = [{"pet_id": p, "item_original_unit_price": "12.00", "check_in_at": fresh(-86400),
                   "expected_checkout_at": fresh(86400), "boarding_admission_check_status": "no_obvious_issue",
                   "boarding_admission_decision": "accepted"} for p in [STORE, pet2, pet3]]
    group = shop.write("createBoardingOrder", "/staff/boarding-orders", "e2-admit",
                       {"customer_id": STORE, "items": admissions}, want=201)
    lodging = order_id(group)
    assert "business_scenario" not in group
    st = {shop.get("getStaffBoarding", f"/staff/boardings/{sid}")["pet_id"]: sid for sid in group["boarding_ids"]}
    a, b, c = st[STORE], st[pet2], st[pet3]
    assert shop.staff_order(lodging)["business_scenario"] is None
    sql(f"UPDATE boarding_stay SET intake_details=JSON_SET(COALESCE(intake_details,JSON_OBJECT()),'$.boarding_feed_allowed',false,'$.diet_restrictions','test restriction') WHERE boarding_id={int(b)}")
    sql(f"UPDATE boarding_stay SET intake_details=JSON_SET(COALESCE(intake_details,JSON_OBJECT()),'$.boarding_feed_allowed',true) WHERE boarding_id={int(c)}")

    def payload(qty=1, sku=snack):
        return {"items": [line(sku, qty)]}

    def submit(sid, key, body=None, *, actor=None, store=STORE, failure=None):
        return shop.write("submitBoardingSnackRequest", f"/customer/stores/{store}/boardings/{sid}/product-requests",
                          "e2-" + key, payload() if body is None else body, actor=actor or shop.customer,
                          want=201, failure=failure)

    def cart():
        return shop.get("getCart", CUST + "/cart", actor=shop.customer)

    def cart_payload(body):
        return {"items":[{"sku_id": i["sku_id"], "cart_quantity": i["requested_quantity"]} for i in body["items"]]}

    def checkout(sid, key):
        row = shop.get("getStaffBoarding", f"/staff/boardings/{sid}")
        return shop.write("confirmBoardingCheckout", ORD+lodging+"/boarding-checkouts", "e2-" + key,
                          {"order_amount_version": row["order_amount_version"],"items":[{
                            "boarding_id": sid,"row_version": row["row_version"],"check_in_at": row["check_in_at"],
                            "actual_checkout_at":fresh(-4)}]}, want=201)

    def count(where):
        return int(sql(f"SELECT COUNT(*) FROM boarding_product_order WHERE {where}"))

    def care_count():
        return sql(f"SELECT COUNT(*) FROM boarding_care_event WHERE boarding_id IN ({int(a)},{int(b)},{int(c)})")

    assert care_count() == "0"
    missing = problem(submit(ABSENT,"missing",failure=MISSING))
    assert problem(submit(a,"other",actor=stranger,failure=MISSING)) == missing
    assert problem(submit(a,"store",store=other_store,failure=MISSING)) == missing
    assert problem(shop.staff_order(lodging,actor=other_staff,failure=MISSING)) == missing
    assert count("TRUE") == 0
    empty = cart()
    mixed = {"items":[line(snack,1),line(regular,1)]}
    submit(a,"mixed",mixed,failure=CONFLICT)
    submit(a,"disabled",payload(sku=disabled),failure=CONFLICT)
    submit(a,"depleted",payload(sku=depleted),failure=(422,"INVENTORY_UNAVAILABLE"))
    submit(a,"aggregate",{"items":[line(snack,20),line(snack,20)]},failure=(422,"INVENTORY_UNAVAILABLE"))
    assert cart() == empty and count("TRUE") == 0
    good = shop.write("replaceCart", CUST+"/cart", "e2-cart", cart_payload(payload(2)), actor=shop.customer, method="PUT")
    cart_body = {"cart_id":good["cart_id"],"row_version":good["row_version"]}
    submit(b,"stale",{**cart_body,"row_version":str(int(good["row_version"])+1)},failure=VERSION)
    assert cart() == good
    nofit = shop.write("replaceCart", CUST+"/cart", "e2-mixed-cart", {**cart_payload(mixed),"row_version":good["row_version"]},
                       actor=shop.customer, method="PUT")
    submit(b,"mixed-cart",{"cart_id":nofit["cart_id"],"row_version":nofit["row_version"]},failure=CONFLICT)
    assert cart() == nofit and count("TRUE") == 0
    good = shop.write("replaceCart", CUST+"/cart","e2-pure-cart",{**cart_payload(payload(2)),"row_version":nofit["row_version"]},
                      actor=shop.customer,method="PUT")
    cart_body = {"cart_id":good["cart_id"],"row_version":good["row_version"]}
    x,y = race(lambda:submit(a,"same"),lambda:submit(a,"same"))
    assert x == y and count(f"boarding_id={int(a)}")==1 and cart() == good
    submit(a,"same",payload(2),failure=(409,"IDEMPOTENCY_CONFLICT"))
    from_cart = submit(b,"same",cart_body)
    assert order_id(x) != order_id(from_cart) and submit(b,"same",cart_body) == from_cart
    assert cart()["items"]==[] and int(cart()["row_version"])==int(good["row_version"])+1
    for row in (x,from_cart):
        oid=order_id(row)
        assert "business_scenario" not in row and not shop.reservations(oid) and shop.funds(oid)==(0,0)
        assert shop.staff_order(oid)["business_scenario"]=="boarding_feed"
    shop.stock(snack,(32,0,32));assert care_count()=="0"
    normal = shop.product_request("e2-ordinary",regular,1)
    assert shop.staff_order(order_id(normal))["business_scenario"]=="normal"
    for row in (x,from_cart,normal):
        assert sql(f"SELECT source_channel FROM consumption_order WHERE order_id={int(order_id(row))}")=="mini_program"
    listed = shop.get("listStaffOrders","/staff/orders?limit=50")["items"]
    assert {order_id(x):"boarding_feed",order_id(from_cart):"boarding_feed",
            order_id(normal):"normal",lodging:None}.items() <= {
                order_id(r):r["business_scenario"] for r in listed}.items()
    checkout(a,"depart-a")
    assert submit(a,"same")==x
    submit(a,"after-depart",failure=CONFLICT)
    assert shop.get("getOwnBoarding",CUST+"/boardings/"+b,actor=shop.customer)["boarding_status"]=="boarding"
    assert shop.staff_order(order_id(x))["order"]["customer_visible_status"]=="pending"
    print("PASS admission/owner isolation, unknown and refused diet, branching, aggregation, untouched cart/stock, scoped replay through checkout, staff read projection",flush=True)

    confirmed = shop.confirm(from_cart,"e2-confirm-two",2)
    assert "business_scenario" not in confirmed
    shop.stock(snack,(32,2,30))
    changed=shop.edit(confirmed,"e2-one",1,transport=True)
    shop.stock(snack,(32,1,31))
    when=fresh(-10)
    pay=shop.payment(changed,"e2-cash-once",when=when)
    assert shop.payment(changed,"e2-cash-once",when=when)==pay
    oid=order_id(from_cart)
    assert shop.funds(oid)==(1,1) and shop.customer_order(oid)["order"]["paid_amount"]=="10.00"
    shop.stock(snack,(31,0,31))
    reference=shop.settlement(shop.staff_order(oid))+"/refund-requests"
    for tag,amount in [("partial","3.00"),("remainder","7.00")]:
        prev=shop.staff_order(oid)["order_amount_version"]
        draft=shop.write("createRefundRequest",reference,"e2-draft-"+tag,{"order_amount_version":prev,
             "refund_allocations":[{"refund_method":"cash","refund_method_amount":amount}]},want=201)
        body={"order_amount_version":shop.staff_order(oid)["order_amount_version"],
              "refund_request_version":draft["refund_request_version"],"refund_reason":"Synthetic verified original tender",
              "refunded_at":fresh(-2)}
        path=f"{reference}/{draft['refund_request_id']}/confirm"
        refund=shop.write("confirmConsumptionRefund",path,"e2-refund-"+tag,body,want=201)
        assert shop.write("confirmConsumptionRefund",path,"e2-refund-"+tag,body,want=201)==refund
    # Real product return is separately recorded, not manufactured by a refund.
    shop.stock(snack,(31,0,31))
    paid = shop.staff_order(oid)
    returned={"order_amount_version":paid["order_amount_version"],"order_item_id":paid["items"][0]["order_item_id"],
              "returned_qty":1,"resale_qty":1,"received_at":fresh(-2)}
    ret=shop.write("recordActualProductReturn",PROD+oid+"/returns","e2-return",returned,want=201)
    assert shop.write("recordActualProductReturn",PROD+oid+"/returns","e2-return",returned,want=201)==ret
    shop.stock(snack,(32,0,32))
    comp=shop.confirm(x,"e2-confirm-exited",1)
    comp=shop.receivable(comp,"e2-zero","0.00")
    waived=shop.waive(shop.staff_order(order_id(x)),"e2-actual-waive")
    assert waived["settlement_status"]=="waived" and shop.funds(order_id(x))==(0,0)
    shop.stock(snack,(31,0,31))
    test_cancel=shop.confirm(submit(b,"cancel"),"e2-cancelable",1)
    shop.cancel(test_cancel,"e2-cancel");shop.stock(snack,(31,0,31))
    due=shop.confirm(submit(b,"expires"),"e2-expiring",1)
    due_id=order_id(due)
    assert sql(f"SELECT TIMESTAMPDIFF(HOUR, UTC_TIMESTAMP(3), order_hold_expires_at) FROM consumption_order WHERE order_id={int(due_id)}") in {"23","24"}
    # Move the clock-relative fixture deadline into the past. The actual scheduler,
    # unchanged and using the existing confirmed hold, performs the cancellation.
    sql(f"""SET @expired=UTC_TIMESTAMP(3)-INTERVAL 1 MINUTE;
UPDATE consumption_order SET order_hold_expires_at=@expired WHERE order_id={int(due_id)};
UPDATE inventory_reservation SET expires_at=@expired WHERE order_id={int(due_id)}""")
    eventually(lambda:shop.order_state(due_id),lambda s:s=="expired","E2 original hold expired",timeout=35)
    shop.stock(snack,(31,0,31))
    assert shop.reservations(due_id)==["released"] and shop.funds(due_id)==(0,0)
    assert care_count() == "0"
    shop.write("recordBoardingCare",f"/staff/boardings/{c}/care-events","e2-independent-care",
               {"boarding_event_type":"feeding","occurred_at":fresh(-5),"boarding_event_visibility":"customer_visible"},want=201)
    assert care_count() == "1"
    # Deterministically force each race winner using real SQL locks in this
    # disposable fixture. No production hooks or fake HTTP responses.
    # Observe the *actual waiting row and its actual blocking connection*, not a
    # possibly truncated query string sampled during a fixed sleep. The driver
    # releases the original row only after the required winning order is proved.
    def wait_for_lock(blocker,table=None):
        assert isinstance(blocker,int) and blocker>0 and table in (None,'product_sku','store_pet')
        suffix=" AND l.OBJECT_NAME='"+table+"'" if table else ''
        stmt=f"""SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.data_lock_waits w
JOIN performance_schema.data_locks l ON w.ENGINE=l.ENGINE AND w.REQUESTING_ENGINE_LOCK_ID=l.ENGINE_LOCK_ID
JOIN performance_schema.threads t ON t.THREAD_ID=w.REQUESTING_THREAD_ID
JOIN performance_schema.threads b ON b.THREAD_ID=w.BLOCKING_THREAD_ID
WHERE b.PROCESSLIST_ID={blocker} AND t.PROCESSLIST_ID IS NOT NULL
AND l.OBJECT_SCHEMA='newpet_dev' AND l.LOCK_STATUS='WAITING'{suffix}"""
        return int(eventually(lambda:sql(stmt,admin=True),str.isdigit,'real row wait behind specified owner '+str(table),timeout=12))
    with ThreadPoolExecutor(2) as workers:
        with sql.held_row('product_sku',snack) as blocker:
            purchase=workers.submit(submit,b,"purchase-before-checkout")
            buyer=wait_for_lock(blocker,'product_sku')
            depart=workers.submit(checkout,b,"checkout-after-purchase")
            checkout_conn=wait_for_lock(buyer)
            assert len({blocker,buyer,checkout_conn})==3 and not purchase.done() and not depart.done()
        winning_receipt=purchase.result(timeout=15)
        b_batch=depart.result(timeout=15)
    print('PASS actual SQL wait chain: hold SKU → purchase owns stay and blocks checkout → release SKU explicitly',flush=True)
    assert b_batch["boarding_ids"]==[b]
    assert submit(b,"purchase-before-checkout")==winning_receipt
    assert shop.staff_order(order_id(winning_receipt))["order"]["customer_visible_status"]=="pending"

    with ThreadPoolExecutor(1) as workers:
        with sql.held_row('store_pet',pet3) as blocker:
            purchase=workers.submit(lambda:choice(lambda:submit(c,"checkout-wins"),{CONFLICT}))
            buyer=wait_for_lock(blocker,'store_pet')
            assert buyer!=blocker and not purchase.done()
            c_batch=checkout(c,"checkout-first")
            assert c_batch["boarding_ids"]==[c] and not purchase.done()
        assert purchase.result(timeout=15)==(False,CONFLICT)
    print('PASS actual SQL wait: purchase waits for pet while checkout completes → release pet explicitly → losing purchase rejected',flush=True)
    assert count(f"boarding_id={int(c)}")==0
    submit(c,"late-new",failure=CONFLICT)
    assert care_count() == "1"
    print("PASS product reservations, edit, recorded cash, partial/full refund, actual return, paid/waived/cancelled history, independent care and checkout race",flush=True)


def clients(base, sql):
    shop = Shop(base, sql)
    tag = {"pet_name":"E2VuePet", "pet_type":"cat","pet_breed":"Fixture"}
    extra = shop.write("createOwnedPet","/customer/pets","e2-vue-own",tag,
                       actor=shop.customer,want=201)["pet_id"]
    second = shop.write("createLocalPet",f"/staff/customers/{STORE}/pets","e2-vue-store",tag,want=201)["pet_id"]
    sql(f"""UPDATE store_pet p JOIN store_customer c ON c.store_id=p.store_id AND c.customer_id=p.customer_id
 SET p.owner_pet_id={int(extra)},p.owner_platform_user_id=c.platform_user_id WHERE p.store_pet_id={int(second)}""")
    group=shop.write("createBoardingOrder","/staff/boarding-orders","e2-vue-admit",{"customer_id":STORE,"items":[
        {"pet_id":p,"item_original_unit_price":"10.00","check_in_at":fresh(-600),"expected_checkout_at":fresh(3600),
         "boarding_admission_check_status":"no_obvious_issue","boarding_admission_decision":"accepted"}
        for p in (STORE,second)]},want=201)
    a,b=group["boarding_ids"]
    snack=shop.create_sku("e2-vue-food",8)["sku_id"]
    regular=shop.create_sku("e2-vue-normal",5)["sku_id"]
    sql(f"UPDATE product_sku SET boarding_feed_enabled=TRUE WHERE sku_id={int(snack)}")
    args={"store":STORE,"boarding":a,"otherBoarding":b,"snackSku":snack,"regularSku":regular,
          "nonProductOrder":order_id(group)}
    subprocess.run(["node",str(ROOT/"tests/verify_m3_2_e2_clients.cjs"),base,json.dumps(args)],
                   check=True,cwd=ROOT)


if __name__ == "__main__":
    main(exercise, client_probe=None, server_env=LOCAL)
    main(clients, client_probe=None, server_env=LOCAL)
    print("PASS real E2 transaction and dual Vue checks; no C2 or production activation.")
