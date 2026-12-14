"""Synthetic M5.1 regression: business operations go through the normal scoped HTTP endpoints.
Entrypoint is isolate.py (fresh loopback DB/cache only); never supply a shared service.
Only counts, classifications and synthetic amounts leave the fixture.
"""
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from threading import Lock
from urllib.parse import urlencode
from verify_m3_1_b import Shop, STORE, INVALID, CONFLICT, race, eventually, order_id
from verify_m3_2_c2 import C2, RECEIVABLE, time_before
from c2_fixture import iso, timestamp

BJ = timezone(timedelta(hours=8))

def guarded(base):
    if not __debug__ or not re.fullmatch(r"http://127\.0\.0\.1:\d+/api/v1", base):
        raise RuntimeError("Use the provided disposable loopback runner, with assertions on.")

def meter(t):
    totals, lock, http = Counter(), Lock(), t.api
    def call(op, *args, **kwargs):
        val = http(op, *args, **kwargs)
        with lock:
            totals[op + ":" + str(kwargs.get("want", 200))] += 1
        return val
    t.api = call
    return lambda: {"checked_http_after_case_setup": sum(totals.values()), "operation_status": dict(sorted(totals.items()))}

def payment(base, sql):
    guarded(base)
    c = C2(base, sql)
    t, meter_read = c.t, meter(c.t)
    # Simulated actual time and entry time differ by more than a day.
    c.initial_at = time_before(90000)
    c.voucher_at = c.initial_at + timedelta(minutes=3)
    o, s = c.original("v10-money", pay=False)
    oid, sid = int(o), int(s)
    row = t.staff_order(o)
    def ledger():
        return c.snapshot(o, s), t.funds(o, settlement=s), t.stock(c.sku)
    pre = ledger()
    assert pre[1] == (0, 0)
    duplicate = [{"payment_method": "cash", "payment_amount": a} for a in ("4.00", "6.00")]
    t.payment(row, "v10-first-duplicate", when=iso(c.initial_at), split=duplicate, failure=INVALID)
    assert ledger() == pre
    initial = t.payment(row, "v10-first", when=iso(c.initial_at))
    assert initial["settlement"]["paid_amount"] == initial["settlement"]["final_receivable_amount"] == "10.00"
    assert t.funds(o, settlement=s) == (1, 1)
    # Original proof is local setup, not a production receipt-registration endpoint.
    ref, _ = c.receivable(o, s, "v10-cap", verified="13.00")
    receipt = c.receipt(o, s, "v10-three", amount="3.00")
    extra = c.receipt(o, s, "v10-over-cap", amount="1.00")
    b = c.body(o, s, ref, receipt)
    material = c.immutable(o, s)
    clean = ledger()
    t.receivable(t.staff_order(o), "v10-locked", "12.00", failure=CONFLICT)
    assert clean == ledger() and material == c.immutable(o, s)
    dup = [dict(b["payment_splits"][0], payment_amount=a) for a in ("1.00", "2.00")]
    c.submit(o, s, "v10-supp-duplicate", dict(b, payment_splits=dup), failure=INVALID)
    c.submit(o, s, "v10-no-cash-time", {k:v for k,v in b.items() if k != "payment_occurred_at"}, failure=INVALID)
    c.submit(o, s, "v10-receipt-time-mismatch", dict(b, payment_occurred_at=iso(c.voucher_at + timedelta(seconds=1))), failure=CONFLICT)
    assert clean == ledger() and material == c.immutable(o, s)
    # The barrier starts two legitimate identical staff submissions. It is not a throughput benchmark.
    commit = lambda: c.submit(o, s, "v10-same-supplement", b)
    a, z = race(commit, commit)
    assert a == z == commit()
    assert a["settlement"]["paid_amount"] == "13.00" and a["settlement"]["final_receivable_amount"] == "10.00"
    assert t.funds(o, settlement=s) == (2, 2)
    after = ledger()
    c.submit(o, s, "v10-another-capped", c.body(o, s, ref, extra, amount="1.00"), failure=RECEIVABLE)
    assert after == ledger() and material == c.immutable(o, s)
    times = sql(f"""SELECT COUNT(*), SUM(p.total_payment_amount), SUM(x.payment_amount),
        SUM(p.payment_occurred_at='{timestamp(c.voucher_at)}'),
        SUM(TIMESTAMPDIFF(HOUR,p.payment_occurred_at,p.payment_confirmed_at)>=24),
        COUNT(DISTINCT x.external_collection_id)
        FROM payment_record p JOIN payment_split x USING (store_id,settlement_id,payment_record_id)
        WHERE p.order_id={oid} AND p.settlement_id={sid} AND p.record_kind='supplement_collection'""")
    assert times == "1\t3.00\t3.00\t1\t1\t1", times
    assert c.settlement(o,s)["paid_amount"] == t.customer_order(o)["order"]["paid_amount"] == "13.00"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='payment.supplement'") == "1"
    assert sql(f"SELECT COUNT(*) FROM idempotency_record WHERE action_key='payment.supplement.{sid}' AND record_state='completed'") == "1"
    return dict(verdict="PASS", rows=["PAY-03","PAY-08"], locked_initial="10.00", appended_cash="3.00",
                final_customer_paid="13.00", original_initial_material_unchanged=True,
                conflicting_initial_and_supplement_splits=[["4.00","6.00"],["1.00","2.00"]],
                duplicate_split_statuses=[400,400], missing_cash_actual_time=400, mismatching_receipt_time=409,
                rejected_reprice_after_payment=409, extra_above_verified_total=409,
                concurrent_identical_requests=2, later_replays=1, supplement_headers=1, supplement_splits=1,
                supplement_audits=1, completed_supplement_keys=1, real_occurrence_vs_entry_hours_min=24,
                boundary="C2 isolated cash only; two-order receipt allocation, real receipt issuer, wallet-only supplement and M4 correction not proved", **meter_read())

def inbox(base, sql):
    guarded(base)
    t=Shop(base, sql)
    meter_read=meter(t)
    sku=t.create_sku("v10-delivery",4)["sku_id"]
    # Defer only two types of newly generated events in this one-time database.
    # This is a model of delivery unavailability, not a network failure test. No financial or message rows are fabricated.
    sql("""CREATE TRIGGER m51_v10_delay BEFORE INSERT ON outbox_event FOR EACH ROW
        SET NEW.next_attempt_at=IF(NEW.event_type IN ('product.confirm','payment.initial'),
            TIMESTAMPADD(HOUR,2,NEW.next_attempt_at),NEW.next_attempt_at)""", admin=True)
    try:
        req=t.product_request("v10-delivery-request",sku)
        confirmed=t.confirm(req,"v10-delivery-confirm",1)
        o=order_id(confirmed)
        res=t.payment(t.staff_order(o),"v10-delivery-payment")
    finally:
        sql("DROP TRIGGER m51_v10_delay",admin=True)
    assert res["settlement"]["paid_amount"] == "10.00" and t.customer_order(o)["order"]["paid_amount"]=="10.00"
    where=f"e.store_id={int(STORE)} AND e.subject_id='{int(o)}' AND e.event_type IN ('product.confirm','payment.initial')"
    def progress():
        return sql(f"SELECT e.event_type,e.delivery_state,e.attempt_count FROM outbox_event e WHERE {where} ORDER BY e.event_type")
    def views(unread=False):
        items=t.get("listOwnMessages","/messages?store_id="+STORE+("&unread_only=true" if unread else ""),actor=t.customer)["items"]
        return {m["message_type"]:m for m in items if m["message_type"] in ("product.confirm","payment.initial")
                and (m.get("jump_target") or {}).get("order_id")==o}, sum(1 for m in items if m["message_type"] in ("product.confirm","payment.initial")
                and (m.get("jump_target") or {}).get("order_id")==o)
    def funds():
        return (t.funds(o), t.stock(sku), sql(f"""SELECT order_status,order_amount_version,(SELECT COUNT(*)
          FROM inventory_movement WHERE sku_id={int(sku)}),(SELECT COUNT(*) FROM payment_record p WHERE p.order_id={int(o)}),
          (SELECT SUM(p.total_payment_amount) FROM payment_record p WHERE p.order_id={int(o)}),
          (SELECT COUNT(*) FROM audit_log WHERE action_key IN ('payment.initial','product.confirm'))
          FROM consumption_order WHERE order_id={int(o)}"""))
    def msgs():
        return sql(f"""SELECT m.message_id,m.message_type,m.message_priority,HEX(m.visible_payload),m.created_at
            FROM in_app_message m JOIN outbox_event e USING(outbox_event_id) WHERE {where} ORDER BY m.message_id""")
    assert progress()=="payment.initial\tpending\t0\nproduct.confirm\tpending\t0" and not msgs() and views()==({},0)
    stable=funds()
    assert stable[0]==(1,1) and stable[1]==(3,0,3)
    # Business while both notices are unprojected: second purchase request is persisted without selling again.
    second=t.product_request("v10-delivery-independent",sku)
    other=order_id(second)
    assert other!=o and t.funds(other)==(0,0) and t.customer_order(other)["order"]["customer_visible_status"]=="pending"
    assert stable==funds()
    cond=f"store_id={int(STORE)} AND subject_id='{int(o)}' AND event_type IN ('product.confirm','payment.initial')"
    sql(f"UPDATE outbox_event SET next_attempt_at=UTC_TIMESTAMP(3) WHERE {cond} AND delivery_state='pending'")
    def delivered(attempts):
        return f"payment.initial\tdelivered\t{attempts}\nproduct.confirm\tdelivered\t{attempts}"
    eventually(progress, lambda p:p==delivered(1), "two projectors complete", 22)
    saved=msgs()
    assert len(saved.splitlines())==2
    shown,n=views()
    assert n==2 and {key:v["message_priority"] for key,v in shown.items()}=={"product.confirm":"important","payment.initial":"normal"}
    read_id=shown["product.confirm"]["message_id"]
    assert t.write("readOwnMessage",f"/messages/{read_id}/read?store_id={STORE}","v10-mark-read",actor=t.customer)=={"acknowledged":True}
    assert set(views(True)[0])=={"payment.initial"}
    # Redeliver the *same* two completed internal event IDs; preserve messages and original read state.
    sql(f"UPDATE outbox_event SET delivery_state='pending',next_attempt_at=UTC_TIMESTAMP(3) WHERE {cond} AND delivery_state='delivered'")
    eventually(progress, lambda p:p==delivered(2), "two original IDs processed twice",22)
    again,n=views()
    assert n==2 and {k:(v["message_id"],v["message_priority"],v["message_summary"]) for k,v in again.items()} == {k:(v["message_id"],v["message_priority"],v["message_summary"]) for k,v in shown.items()}
    assert msgs()==saved and stable==funds() and set(views(True)[0])=={"payment.initial"}
    assert sql(f"SELECT COUNT(*) FROM outbox_channel_delivery d JOIN outbox_event e USING(outbox_event_id) WHERE {where}")=="0"
    assert t.customer_order(o)["order"]["paid_amount"]=="10.00"
    return dict(verdict="PASS", rows=["TECH-02"], model="deferred local in-app projection, no WeChat handoff",
        initially_due_but_test_deferred=2, visible_while_deferred=0, new_purchase_while_deferred=1,
        two_event_priorities=["important","normal"], attempts_per_event_after_replay=[2,2], visible_after_replay=2,
        original_ids_content_read_state_and_ledger_unchanged=True, formal_channel_deliveries=0,
        original_cash="10.00", units_sold=1, **meter_read())

def read(base,sql):
    guarded(base)
    t=Shop(base,sql)
    meter_read=meter(t)
    seller,sid=t.staff("join")
    full="+86"+"199"+"0"*6+"10"
    national=full[3:]
    assert len(national)==11
    day=datetime.now(BJ).date()-timedelta(days=4)
    at=datetime.combine(day,datetime.min.time(),tzinfo=BJ)
    stamps=[at-timedelta(milliseconds=1),at]
    sql(f"UPDATE store_customer SET customer_contact_mobile='{full}' WHERE store_id={int(STORE)} AND customer_id={int(STORE)}")
    auth_mobile=sql(f"SELECT p.verified_mobile FROM platform_user p JOIN store_customer c USING(platform_user_id) WHERE c.customer_id={int(STORE)} AND c.store_id={int(STORE)}")
    assert auth_mobile and auth_mobile.removeprefix("+86")!=national
    sku=t.create_sku("v10-read",6)["sku_id"]
    originals=[]
    for i,stamp in enumerate(stamps):
        tag="v10-read-"+str(i)
        w=t.get("getStaffWallet","/staff/customers/"+STORE+"/wallet")
        rid=t.write("recordRecharge","/staff/customers/"+STORE+"/recharges",tag+"-register",
           {"row_version":w["row_version"],"recharge_paid_amount":"21.00","payment_method":"cash",
            "occurred_at":iso(stamp-timedelta(minutes=10))},want=201)["recharge_id"]
        oid=order_id(t.confirm(t.product_request(tag+"-req",sku),tag+"-confirm",1,actor=seller,staff=sid))
        # Sole fixture-time override: list filters are based on creation, not on earlier cash occurrence.
        dbstamp=timestamp(stamp)
        sql(f"UPDATE wallet_recharge SET created_at='{dbstamp}' WHERE store_id={int(STORE)} AND recharge_id={int(rid)}; UPDATE consumption_order SET created_at='{dbstamp}' WHERE store_id={int(STORE)} AND order_id={int(oid)}")
        originals.append((rid,oid))
    def look(phone,actor=seller,**kw):
        q=urlencode(dict(customer_mobile=phone,**kw))
        r=t.get("listRecharges","/staff/recharges?"+q,actor=actor)["items"]
        d=t.get("listOwnPerformanceOrders","/staff/performance/me/orders?"+q,actor=actor)["items"]
        return [x["recharge_id"] for x in r],[x["order_id"] for x in d]
    want=([x[0] for x in reversed(originals)],[x[1] for x in reversed(originals)])
    for stored in (national,full):
        sql(f"UPDATE store_customer SET customer_contact_mobile='{stored}' WHERE store_id={int(STORE)} AND customer_id={int(STORE)}")
        for query in (national,full):
            assert look(query)==want
            for stamp,(rid,oid) in zip(stamps,originals):
                y=stamp.date().isoformat()
                assert look(query,customer_id=STORE,date_from=y,date_to=y)==([rid],[oid])
        assert look(auth_mobile)==([],[])
    assert look(full,actor=t.owner)==(want[0],[])
    owner=t.get("listStaffOrders","/staff/orders?"+urlencode({"order_performance_staff_id":sid}))["items"]
    assert {order_id(o) for o in owner}==set(want[1])
    t.get("listStaffOrders","/staff/orders?"+urlencode({"order_performance_staff_id":sid}),actor=seller,failure=(403,"ACTION_FORBIDDEN"))
    return dict(verdict="PASS", rows=["READ-01"], formats_by_storage_and_lookup=4, all_original_ids_match=True,
                total_records_each_query=[2,2], exact_date_cells=8, records_per_date=[1,1],
                boundary_local=["23:59:59.999","00:00:00.000"], auth_mobile_used_as_fallback=False,
                owner_filtered_original_orders=2, clerk_assignment_filter_status=403,
                boundary="current build business replay; does not rerun prior full cross-store checks or true device",**meter_read())
