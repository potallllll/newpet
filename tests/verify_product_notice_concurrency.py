"""Local regression: legitimate recharge, product requests and the normal in-app projector overlap.
Uses the disposable verify_k2 harness; no retries on a failed business request and no external delivery.
"""
import re
from time import sleep

from verify_k2 import main
from verify_m3_1_b import OWN, STORE, Shop, eventually, happened, order_id, race


MODES = {"NEWPET_WALLET_LOCAL_RECHARGE_ENABLED": "true"}
RECHARGES = 6
REQUESTS = 12


def scenario(base, sql):
    if not __debug__ or not re.fullmatch(r"http://127\.0\.0\.1:\d+/api/v1", base):
        raise RuntimeError("Run the disposable loopback fixture with assertions enabled.")
    shop = Shop(base, sql)
    sku = shop.create_sku("notice-and-purchase", 24)["sku_id"]
    occurred = happened()

    def recharges():
        receipts = []
        for i in range(RECHARGES):
            wallet = shop.get("getStaffWallet", f"/staff/customers/{STORE}/wallet")
            body = {"row_version": wallet["row_version"], "recharge_paid_amount": "4.00",
                    "payment_method": "cash", "occurred_at": occurred}
            key = f"notice-recharge-{i}"
            result = shop.write("recordRecharge", f"/staff/customers/{STORE}/recharges", key, body, want=201)
            receipts.append(result["recharge_id"])
            # Replay a successfully committed write only; never hide a failed initial request.
            if i == 0:
                assert shop.write("recordRecharge", f"/staff/customers/{STORE}/recharges", key, body, want=201) == result
            sleep(.37)
        return receipts

    def orders():
        receipts = []
        for i in range(REQUESTS):
            key = f"notice-request-{i}"
            body = None
            if i % 3 == 0:
                prior = shop.get("getCart", OWN + "/cart", actor=shop.customer)
                edit = {"items": [{"sku_id": sku, "cart_quantity": 1}]}
                if prior["row_version"] is not None:
                    edit["row_version"] = prior["row_version"]
                cart = shop.write("replaceCart", OWN + "/cart", f"notice-cart-{i}", edit,
                                  actor=shop.customer, method="PUT")
                body = {"cart_id": cart["cart_id"], "row_version": cart["row_version"]}
            request = shop.product_request(key, sku, body=body)
            receipts.append(order_id(request))
            if i % 3 == 0:
                assert shop.product_request(key, sku, body=body) == request
                assert shop.get("getCart", OWN + "/cart", actor=shop.customer)["items"] == []
            sleep(.22)
        return receipts

    recharge_ids, order_ids = race(recharges, orders)
    assert len(set(recharge_ids)) == RECHARGES and len(set(order_ids)) == REQUESTS
    assert sql(f"""SELECT COUNT(*),SUM(recharge_paid_amount) FROM wallet_recharge
                    WHERE store_id={int(STORE)}""") == f"{RECHARGES}\t24.00"
    assert sql(f"""SELECT COUNT(*),SUM(principal_delta) FROM wallet_ledger
                    WHERE store_id={int(STORE)} AND event_kind='recharge'""") == f"{RECHARGES}\t24.00"
    assert sql(f"""SELECT COUNT(*) FROM consumption_order WHERE store_id={int(STORE)}
                    AND order_type='product' AND order_status='requested'""") == str(REQUESTS)
    shop.stock(sku, (24, 0, 24))
    assert sql("SELECT COUNT(*) FROM payment_record") == "0"

    expected = {
        ("wallet.recharged", rid) for rid in recharge_ids
    } | {("product.request", oid) for oid in order_ids}

    def projected():
        rows = sql(f"""SELECT e.event_type,e.subject_id,e.delivery_state,e.attempt_count,
                              m.message_type,IF(m.store_id=e.store_id AND m.recipient_user_id=c.platform_user_id,1,0)
                         FROM outbox_event e LEFT JOIN in_app_message m USING(outbox_event_id)
                         JOIN store_customer c ON c.store_id=e.store_id AND c.customer_id={int(STORE)}
                        WHERE e.store_id={int(STORE)} AND e.event_type IN ('wallet.recharged','product.request')""")
        lines = [line.split("\t") for line in rows.splitlines()]
        return len(lines) == len(expected) and {(r[0], r[1]) for r in lines} == expected and all(
            row[2:] == ["delivered", "1", row[0], "1"] for row in lines
        )

    eventually(projected, bool, "each original event delivered once to the authorized account", timeout=40)
    assert sql("""SELECT COUNT(*) FROM outbox_channel_delivery d JOIN outbox_event e USING(outbox_event_id)
                    WHERE e.event_type IN ('wallet.recharged','product.request')""") == "0"
    assert sql("""SELECT COUNT FROM information_schema.INNODB_METRICS WHERE NAME='lock_deadlocks'""",
               admin=True) == "0"
    print("PASS 6 recharges, 12 original requests (4 from carts), 5 committed receipt replays, 18 in-app notices, "
          "unchanged stock, no new payment, no deadlock, no external delivery", flush=True)


if __name__ == "__main__":
    main(scenario, None, server_env=MODES)
