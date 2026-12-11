"""Local isolated regression: ordinary boarding admission (with in-app notices) overlaps the same customer's
cart edits. No retries/production switches or external senders. Run via the disposable verify_k2 harness."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import sleep

from verify_k2 import main
from verify_m3_1_b import Shop, STORE, eventually
from verify_m3_2_e2 import CUST, LOCAL, fresh


def scenario(base, sql):
    shop = Shop(base, sql)
    sku = shop.create_sku("notice-cart-overlap", 15)["sku_id"]
    pets = []
    for i in range(9):
        body = {"pet_name": f"Overlap{i}", "pet_type": "cat", "pet_breed": "Fixture"}
        own = shop.write("createOwnedPet", "/customer/pets", f"over-oc-{i}", body,
                         actor=shop.customer, want=201)["pet_id"]
        local = shop.write("createLocalPet", f"/staff/customers/{STORE}/pets", f"over-sc-{i}",
                           body, want=201)["pet_id"]
        # Same verified customer/pet association fixture as the original E2 scenario.
        sql(f"""UPDATE store_pet p JOIN store_customer c ON c.store_id=p.store_id AND c.customer_id=p.customer_id
             SET p.owner_pet_id={int(own)},p.owner_platform_user_id=c.platform_user_id
             WHERE p.store_pet_id={int(local)}""")
        pets.append(local)
    ready = Event()

    def admissions():
        ready.wait()
        for i, pet in enumerate(pets):
            entry = {"pet_id": pet, "item_original_unit_price": "12.00", "check_in_at": fresh(-600),
                     "expected_checkout_at": fresh(86400), "boarding_admission_check_status": "no_obvious_issue",
                     "boarding_admission_decision": "accepted"}
            row = shop.write("createBoardingOrder", "/staff/boarding-orders", f"over-ad-{i}",
                             {"customer_id": STORE, "items": [entry]}, want=201)
            assert len(row["boarding_ids"]) == 1
            sleep(.17)

    def edits():
        ready.wait()
        version = None
        for i in range(38):  # Account remains below the normal write rate limit.
            qty = 1 + i % 2
            body = {"items": [{"sku_id": sku, "cart_quantity": qty}]}
            if version is not None:
                body["row_version"] = version
            row = shop.write("replaceCart", CUST + "/cart", f"over-ca-{i}", body,
                             actor=shop.customer, method="PUT")
            version = row["row_version"]
            assert len(row["items"]) == 1 and row["items"][0]["cart_quantity"] == qty

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(admissions), pool.submit(edits)]
        ready.set()
        for task in tasks:
            task.result()  # In particular, a natural 503 fails the test immediately; never retry a write.

    expected = str(len(pets))
    assert sql("SELECT COUNT(*) FROM outbox_event WHERE event_type='boarding.checked_in'") == expected
    # Confirm exactly one projection per original event and no unintended recipient/store.
    def delivered():
        return sql("""SELECT CONCAT_WS(',',COUNT(*),COUNT(DISTINCT m.outbox_event_id),
                             COALESCE(SUM(m.recipient_user_id=c.platform_user_id AND m.store_id=e.store_id),0))
                        FROM in_app_message m
                        JOIN outbox_event e ON e.outbox_event_id=m.outbox_event_id
                        JOIN boarding_stay b ON b.store_id=e.store_id AND CAST(b.boarding_id AS CHAR)=e.subject_id
                        JOIN store_customer c ON c.store_id=b.store_id AND c.customer_id=b.customer_id
                       WHERE e.event_type='boarding.checked_in'""")
    eventually(delivered, lambda x: x == ','.join([expected] * 3), "one authorized message per boarding")
    print("PASS 9 genuine boarding admissions/notices, 38 cart edits, one message per event for the right recipient/store")


if __name__ == "__main__":
    main(scenario, None, server_env=LOCAL)
