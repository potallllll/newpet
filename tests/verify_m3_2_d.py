"""D acceptance: isolated MySQL/Redis, local mock identities, real HTTP, real dual-Vue.

No provider calls or actual money. A successful result is C1-only (not C2 supplements).
The default entry ALWAYS runs all sub-suites and dual-Vue. --java may select Java 21.
"""
import json
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

from verify_k2 import main as sandbox
from verify_m3_1_b import Shop, STORE, line, order_id, INVALID, CONFLICT, MISSING, VERSION, choice, race
from verify_m3_2_d_posting import at, LOCAL, LIMIT, USED, OWNER, ROOT, WALLET

TESTS = Path(__file__).resolve().parent
A, B = "getStaffSettlementRefundSummary", "getStaffRechargeRefundSummary"


def evidence(base, sql):
    shop = Shop(base, sql)
    staff, _ = shop.staff()
    _, foreign = shop.other()
    sku = shop.create_sku("d-seven", 30)["sku_id"]

    def balance():
        return shop.get("getStaffWallet", WALLET)

    def charge(key, principal, bonus="0.00", gift=None):
        req = {"row_version":balance()["row_version"],"recharge_paid_amount":principal,
               "recharge_bonus_amount":bonus,"wallet_note":"isolated D regression",
               "payment_method":"cash","occurred_at":at(-86400)}
        if gift:
            req["recharge_bonus_coupon_items"]=[{"coupon_template_id":gift,"coupon_grant_quantity":1}]
        return shop.write("recordRecharge",ROOT+"/recharges",key,req,want=201)["recharge_id"]

    def summary(recharge, params=None, **kw):
        return shop.get(B,ROOT+"/recharges/"+recharge+"/refund-summary"+(
            "?"+urlencode(params) if params else ""),**kw)

    def back(recharge, key, amount, mode="standard", **kw):
        return shop.write("recordRechargeRefund",ROOT+"/recharges/"+recharge+"/refunds",key,
            {"row_version":balance()["row_version"],"returned_principal":amount,"refund_mode":mode,
             "wallet_change_reason":"isolated original refund proof","occurred_at":at()},want=201,**kw)

    def make_order(key, qty):
        return shop.write("createCounterProductOrder","/staff/product-orders",key,{
            "customer_id":STORE,"items":[line(sku,qty)],"final_receivable_amount":f"{10*qty}.00"},want=201)

    def pay(path, version, method, amount, key, lock=None):
        body={"order_amount_version":version,"final_receivable_amount":amount,
              "payment_splits":[{"payment_method":method,"payment_amount":amount}],"payment_occurred_at":at(-1)}
        if lock:
            body["coupon_lock_token"]=lock
        return shop.write("recordInitialPayment",path+"/payments",key,body,want=201)

    def draft(path,ver,key,allocations,**kw):
        return shop.write("createRefundRequest",path+"/refund-requests",key,{
            "order_amount_version":ver,"refund_allocations":[{"refund_method":m,"refund_method_amount":n}
            for m,n in allocations]},want=201,**kw)

    def refund(path,ver,row,key,**kw):
        return shop.write("confirmConsumptionRefund",path+"/refund-requests/"+row["refund_request_id"]+"/confirm",key,
            {"order_amount_version":ver,"refund_request_version":row["refund_request_version"],
             "refund_reason":"synthetic offline proof","refunded_at":at()},want=201,**kw)

    def invariant():
        assert sql("""SELECT w.bonus_balance=COALESCE((SELECT SUM(a.delta_amount) FROM wallet_bonus_allocation a
            WHERE a.wallet_account_id=w.wallet_account_id AND a.store_id=w.store_id),0)
            FROM wallet_account w WHERE w.store_id=910001 AND w.customer_id=910001""")=="1"

    # 06: literal 20 -> 10 -> 20 on one real source, positive and negative edges retained.
    original=charge("d6-charge","10.00","20.00")
    spent=make_order("d6-sale",2)
    s=shop.settlement(spent)
    pay(s,spent["order_amount_version"],"wallet","20.00","d6-pay")
    assert balance()["bonus_balance"]=="10.00"
    ver=shop.staff_order(order_id(spent))["order_amount_version"]
    drafted=draft(s,ver,"d6-draft",[("wallet","20.00")])
    refund(s,ver,drafted,"d6-refund")
    assert balance()["bonus_balance"]=="20.00" and summary(original)["bonus_ever_used"] is True
    assert sql(f"""SELECT l.event_kind,a.delta_amount FROM wallet_bonus_allocation a JOIN wallet_ledger l
        USING(store_id,wallet_account_id,balance_ledger_id) WHERE a.recharge_id={int(original)}
        AND l.event_kind IN ('consumption','consumption_refund') ORDER BY a.balance_ledger_id""")=="consumption\t-10.00\nconsumption_refund\t10.00"
    back(original,"d6-standard","1.00",failure=USED)
    invariant()

    # 03: cumulative original-principal ratio, HALF_UP once, and no zero allocation events.
    half=charge("d3-charge","100.00","1.00")
    rid=[]
    for key,bonus,rows in [("d3-first","0.01","1"),("d3-second","0.00","0")]:
        result=back(half,key,"0.50")
        fact=int(result["recharge_refund_id"])
        rid.append(str(fact))
        assert sql(f"SELECT recalled_bonus FROM wallet_recharge_refund WHERE recharge_refund_id={fact}")==bonus
        assert sql(f"""SELECT COUNT(*) FROM wallet_bonus_allocation a JOIN wallet_ledger l
            USING(store_id,wallet_account_id,balance_ledger_id)
            WHERE l.event_kind='recharge_refund' AND l.fact_id={fact}""")==rows
        invariant()
    first=summary(half,{"limit":1})
    assert first["refunds"][0]["recharge_refund_id"]==rid[0] and first["next_cursor"]
    zero=charge("d3-zero","20.00")
    zero_fact=int(back(zero,"d3-no-gift","0.50")["recharge_refund_id"])
    assert sql(f"SELECT recalled_bonus FROM wallet_recharge_refund WHERE recharge_refund_id={zero_fact}")=="0.00"
    assert sql(f"""SELECT COUNT(*) FROM wallet_bonus_allocation a JOIN wallet_ledger l
        USING(store_id,wallet_account_id,balance_ledger_id) WHERE l.event_kind='recharge_refund' AND l.fact_id={zero_fact}""")=="0"
    invariant()
    cursor=first["next_cursor"]
    page=summary(half,{"limit":1,"cursor":cursor})
    assert page["row_version"]!=first["row_version"] and [r["recharge_refund_id"] for r in page["refunds"]]==[rid[1]]
    assert page["next_cursor"] is None and page["cumulative_returned_principal"]=="1.00"
    for other,actor in [(zero,shop.owner),(half,staff)]:
        summary(other,{"limit":1,"cursor":cursor},actor=actor,failure=INVALID)
    summary(half,{"limit":51},failure=INVALID)
    summary(half,actor=foreign,failure=MISSING)

    # 05: partial leaves original gift coupon lock alone, later real redemption changes eligibility.
    tpl=shop.write("createCouponTemplate","/owner/coupon-templates","d5-template",{
        "coupon_name":"D source gift","terms":{"coupon_type":"direct_discount","discount_amount":"1.00",
        "validity_days":7,"applicable_scope":{"business_types":["product"],"sku_ids":[sku]}}},want=201)["coupon_template_id"]
    gift=charge("d5-charge","10.00","2.00",tpl)
    coupon=sql(f"SELECT coupon_instance_id FROM coupon_instance WHERE source_recharge_id={int(gift)}")
    o=make_order("d5-sale",1)
    sp=shop.settlement(o)
    quote=shop.write("lockSettlementCoupon",sp+"/coupon-lock","d5-lock",{
        "order_amount_version":o["order_amount_version"],"coupon_instance_id":coupon},method="PUT")
    def lock_row():
        return sql(f"SELECT order_id,settlement_id,HEX(lock_token),lock_expires_at FROM coupon_settlement_lock WHERE coupon_instance_id={int(coupon)}")
    earlier=lock_row()
    assert earlier
    back(gift,"d5-part","2.00")
    assert lock_row()==earlier and summary(gift)["gift_coupon_ever_used"] is False
    pay(sp,quote["settlement"]["order_amount_version"],"cash","9.00","d5-payment",quote["coupon_lock_token"])
    assert summary(gift)["gift_coupon_ever_used"] is True
    back(gift,"d5-staff-standard","8.00",actor=staff,failure=USED)
    back(gift,"d5-owner-standard","8.00",failure=USED)
    back(gift,"d5-staff-manual","8.00","owner_manual",actor=staff,failure=OWNER)
    before=balance()["bonus_balance"]
    back(gift,"d5-owner-manual","8.00","owner_manual")
    assert balance()["bonus_balance"]==before and summary(gift)["recharge_remaining_principal"]=="0.00"

    # 01/02: cash origin; actual HTTP contenders for one editable draft, no synthetic duplicate.
    cash=make_order("d1-cash",1)
    cp=shop.settlement(cash)
    receipt=pay(cp,cash["order_amount_version"],"cash","10.00","d1-pay")
    snapshot=shop.get(A,cp+"/refund-summary")
    assert snapshot["channels"]==[{"payment_method":"cash","paid_amount":"10.00","refunded_amount":"0.00","remaining_refundable_amount":"10.00"}]
    v=snapshot["order_amount_version"]
    def facts():
        return sql("""SELECT (SELECT COUNT(*) FROM refund_record),(SELECT COUNT(*) FROM wallet_ledger),
                (SELECT COUNT(*) FROM audit_log WHERE action_key LIKE 'refund.%')""")
    observed=facts()
    for method in ["wallet","wechat"]:
        draft(cp,v,"d1-wrong-"+method,[(method,"1.00")],failure=LIMIT)
    draft(cp,v,"d1-duplicate",[("cash","1.00"),("cash","1.00")],failure=INVALID)
    assert facts()==observed
    dr=draft(cp,v,"d2-create",[("cash","7.00")])
    outcomes=race(lambda:choice(lambda:refund(cp,v,dr,"d2-first"),{VERSION}),
                  lambda:choice(lambda:refund(cp,v,dr,"d2-other",actor=staff),{VERSION}))
    assert sum(ok for ok,_ in outcomes)==1
    now=shop.get(A,cp+"/refund-summary")
    assert now["total_refundable_amount"]=="3.00"
    draft(cp,now["order_amount_version"],"d2-still-over",[("cash","7.00")],failure=LIMIT)
    assert sql(f"SELECT COUNT(*) FROM refund_record WHERE settlement_id={int(cash['settlements'][0]['settlement_id'])}")=="1"
    shop.get(A,cp+"/refund-summary",actor=foreign,failure=MISSING)

    # Both sides of source integrity: a scoped but contradictory received amount is not an
    # authentic zero, and the message cannot reveal the missing fact/another customer's data.
    pid=int(receipt["payment_record_id"])
    sql(f"UPDATE payment_record SET total_payment_amount=11.00 WHERE payment_record_id={pid}")
    try:
        err=shop.get(A,cp+"/refund-summary",failure=CONFLICT)
        assert err["detail"]==PROVENANCE_MESSAGE
    finally:
        sql(f"UPDATE payment_record SET total_payment_amount=10.00 WHERE payment_record_id={pid}")
    assert shop.get(A,cp+"/refund-summary")["total_refundable_amount"]=="3.00"
    sql(f"UPDATE wallet_recharge SET recharge_paid_amount=recharge_paid_amount+1.00 WHERE recharge_id={int(zero)}")
    try:
        err=summary(zero,failure=CONFLICT)
        assert err["detail"]==PROVENANCE_MESSAGE
    finally:
        sql(f"UPDATE wallet_recharge SET recharge_paid_amount=recharge_paid_amount-1.00 WHERE recharge_id={int(zero)}")
    assert summary(zero)["recharge_paid_amount"]=="20.00"
    print("PASS D source, historical ASC pagination, proof failure, half-cent and dynamic eligibility",flush=True)


# A wire-level problem, not a human-invented inference of zero refundable.
PROVENANCE_MESSAGE = "暂无法核对原记录，暂不能办理退款。请核对原订单或充值记录后再试。"


def boarding_and_vue(base,sql):
    shop=Shop(base,sql)
    shop.staff()
    shop.other()
    def credit(key,n):
        info=shop.get("getStaffWallet",WALLET)
        return shop.write("recordRecharge",ROOT+"/recharges",key,{
            "row_version":info["row_version"],"recharge_paid_amount":n,"recharge_bonus_amount":"0.00",
            "wallet_note":"isolated dual-client fixture","payment_method":"cash","occurred_at":at(-86400)},want=201)["recharge_id"]
    credit("d1-board-wallet","100.00")
    p=shop.write("createLocalPet","/staff/customers/910001/pets","d1-second-pet",{
        "pet_name":"Second","pet_type":"cat","pet_breed":"mixed"},want=201)["pet_id"]
    cutoff=(datetime.now(timezone(timedelta(hours=8)))-timedelta(days=3)).replace(hour=3,minute=0,second=0,microsecond=0)
    bo=shop.write("createBoardingOrder","/staff/boarding-orders","d1-two-stays",{
        "customer_id":STORE,"items":[{"pet_id":pid,"item_original_unit_price":"10.00",
            "check_in_at":(cutoff-timedelta(hours=1)).isoformat(),"expected_checkout_at":(cutoff+timedelta(days=2)).isoformat(),
            "boarding_admission_check_status":"no_obvious_issue","boarding_admission_decision":"accepted"}
            for pid in (STORE,p)]},want=201)
    parent="/staff/orders/"+bo["order"]["order_id"]
    batches=[]
    for stay_id,method in zip(bo["boarding_ids"],("wechat","wallet")):
        stay=shop.get("getStaffBoarding","/staff/boardings/"+stay_id)
        ver=shop.get("getStaffOrder",parent)["order_amount_version"]
        batch=shop.write("confirmBoardingCheckout",parent+"/boarding-checkouts","d1-end-"+method,{
            "order_amount_version":ver,"items":[{"boarding_id":stay_id,"row_version":stay["row_version"],
            "check_in_at":stay["check_in_at"],"actual_checkout_at":cutoff.isoformat()}]},want=201)
        sp=parent+"/settlements/"+batch["settlement_id"]
        ver=shop.get("getStaffSettlement",sp)["order_amount_version"]
        assert batch["final_receivable_amount"]=="10.00"
        shop.write("recordInitialPayment",sp+"/payments","d1-board-pay-"+method,{
            "order_amount_version":ver,"final_receivable_amount":"10.00",
            "payment_splits":[{"payment_method":method,"payment_amount":"10.00"}],"payment_occurred_at":at(-1)},want=201)
        batches.append((batch["settlement_id"],sp,method))
    def counts():
        return sql("""SELECT (SELECT COUNT(*) FROM refund_record),(SELECT COUNT(*) FROM wallet_ledger),
            (SELECT COUNT(*) FROM audit_log WHERE action_key LIKE 'refund.%')""")
    before=counts()
    for idx,(_,sp,method) in enumerate(batches):
        view=shop.get(A,sp+"/refund-summary")
        assert [c["payment_method"] for c in view["channels"]]==[method]
        other=batches[1-idx][2]
        shop.write("createRefundRequest",sp+"/refund-requests","d1-cross-"+method,{
            "order_amount_version":view["order_amount_version"],
            "refund_allocations":[{"refund_method":other,"refund_method_amount":"1.00"}]},failure=LIMIT)
    assert counts()==before
    # 07: independent unconsumed recharge + nontrivial same-customer original bill; real Vue
    # drives different staff/customer accounts. CI always runs this. No synthetic HTTP stubs.
    source=credit("d7-clean","30.00")
    sku=shop.create_sku("d7-vue",2)["sku_id"]
    order=shop.write("createCounterProductOrder","/staff/product-orders","d7-source",{
        "customer_id":STORE,"items":[line(sku,1)],"final_receivable_amount":"10.00"},want=201)
    sp=shop.settlement(order)
    shop.write("recordInitialPayment",sp+"/payments","d7-pay",{
        "order_amount_version":order["order_amount_version"],"final_receivable_amount":"10.00",
        "payment_splits":[{"payment_method":"wallet","payment_amount":"10.00"}],"payment_occurred_at":at(-1)},want=201)
    settle=order["settlements"][0]["settlement_id"]
    # Wallet refunds are ordered against the genuine debit timestamp (ms precision), not
    # the manually supplied payment occurrence above. The Vue time fields use whole seconds.
    debit_us=int(sql(f"""SELECT TIMESTAMPDIFF(MICROSECOND, '1970-01-01 00:00:00', w.occurred_at)
        FROM wallet_ledger w JOIN payment_record p
          ON p.store_id=w.store_id AND p.payment_record_id=w.fact_id
        WHERE w.event_kind='consumption' AND p.store_id={int(STORE)}
          AND p.order_id={int(order_id(order))} AND p.settlement_id={int(settle)}
          AND p.record_kind='initial_settlement'"""))
    refund_at_ms=((debit_us+999999)//1000000)*1000
    deadline=time.monotonic()+5
    while (time.time_ns()//1000000<refund_at_ms or int(sql(
           "SELECT TIMESTAMPDIFF(MICROSECOND, '1970-01-01 00:00:00', UTC_TIMESTAMP(3))"))<refund_at_ms*1000):
        assert time.monotonic()<deadline, "isolated client/database clocks have not reached a legal refund time"
        time.sleep(0.02)
    fixture={"store_id":STORE,"customer_id":STORE,"order_id":order_id(order),"settlement_id":settle,"recharge_id":source,
             "order_refund_at_ms":refund_at_ms}
    subprocess.run(["node",str(TESTS/"verify_m3_2_d_clients.cjs"),base,json.dumps(fixture)],cwd=TESTS.parent,timeout=180,check=True)
    # The amount and source are from database facts, never counts of JS callbacks.
    assert sql(f"SELECT COUNT(*),SUM(refund_requested_amount) FROM refund_record WHERE settlement_id={int(settle)}")=="1\t1.00"
    assert sql(f"SELECT COUNT(*),SUM(returned_principal) FROM wallet_recharge_refund WHERE recharge_id={int(source)}")=="1\t1.00"
    assert sql(f"""SELECT COUNT(*) FROM wallet_ledger l JOIN refund_record r ON r.store_id=l.store_id AND r.refund_record_id=l.fact_id
        WHERE l.event_kind='consumption_refund' AND r.settlement_id={int(settle)}""")=="1"
    assert sql(f"""SELECT COUNT(*) FROM wallet_ledger l JOIN wallet_recharge_refund r ON r.store_id=l.store_id AND r.recharge_refund_id=l.fact_id
        WHERE l.event_kind='recharge_refund' AND r.recharge_id={int(source)}""")=="1"
    print("PASS D distinct boarding-batch sources and two genuine local Vue receipt facts",flush=True)


def audit_refusals(base, sql):
    """Malformed timestamps and two independently scoped missing-evidence fixtures."""
    shop=Shop(base,sql)
    _, foreign=shop.other()
    sku=shop.create_sku("d-audit-refusals",8)["sku_id"]
    template=shop.write("createCouponTemplate","/owner/coupon-templates","d-audit-gift",{
        "coupon_name":"D synthetic provenance control","terms":{"coupon_type":"direct_discount",
            "discount_amount":"1.00","validity_days":7,
            "applicable_scope":{"business_types":["product"],"sku_ids":[sku]}}},want=201)["coupon_template_id"]

    def customer_path(customer):
        return "/staff/customers/"+customer

    def credit(customer,key,principal,bonus,gift=False):
        path=customer_path(customer)
        current=shop.get("getStaffWallet",path+"/wallet")
        body={"row_version":current["row_version"],"recharge_paid_amount":principal,
              "recharge_bonus_amount":bonus,"wallet_note":"isolated original credit proof",
              "payment_method":"cash","occurred_at":at(-86400)}
        if gift:
            body["recharge_bonus_coupon_items"]=[{"coupon_template_id":template,"coupon_grant_quantity":1}]
        return shop.write("recordRecharge",path+"/recharges",key,body,want=201)["recharge_id"]

    def recharge_path(customer,recharge):
        return customer_path(customer)+"/recharges/"+recharge

    def recharge_body(customer,timestamp=None):
        return {"row_version":shop.get("getStaffWallet",customer_path(customer)+"/wallet")["row_version"],
                "returned_principal":"1.00","refund_mode":"standard",
                "wallet_change_reason":"synthetic original credit proof","occurred_at":timestamp or at()}

    def sale(key,method,qty,refund_amount):
        o=shop.write("createCounterProductOrder","/staff/product-orders","d-audit-order-"+key,{
            "customer_id":STORE,"items":[line(sku,qty)],"final_receivable_amount":f"{qty*10}.00"},want=201)
        route=shop.settlement(o)
        original=shop.write("recordInitialPayment",route+"/payments","d-audit-payment-"+key,{
            "order_amount_version":o["order_amount_version"],"final_receivable_amount":f"{qty*10}.00",
            "payment_splits":[{"payment_method":method,"payment_amount":f"{qty*10}.00"}],
            "payment_occurred_at":at(-180)},want=201)
        version=shop.staff_order(order_id(o))["order_amount_version"]
        d=shop.write("createRefundRequest",route+"/refund-requests","d-audit-create-"+key,{
            "order_amount_version":version,"refund_allocations":[
                {"refund_method":method,"refund_method_amount":refund_amount}]},want=201)
        return (original["payment_record_id"],route+"/refund-requests/"+d["refund_request_id"]+"/confirm",
                {"order_amount_version":version,"refund_request_version":d["refund_request_version"],
                 "refund_reason":"synthetic original consumption proof","refunded_at":at()})

    def snapshot():
        # Immutable facts/counts as well as the mutable balances, drafts, quotes and coupons.
        # Do not include async outbox delivery lease columns; only fact insertion is relevant.
        return sql("""SELECT * FROM wallet_account ORDER BY wallet_account_id;
            SELECT * FROM wallet_recharge ORDER BY recharge_id;
            SELECT * FROM wallet_recharge_refund ORDER BY recharge_refund_id;
            SELECT * FROM wallet_ledger ORDER BY balance_ledger_id;
            SELECT * FROM wallet_bonus_allocation ORDER BY balance_ledger_id,recharge_id;
            SELECT * FROM consumption_order ORDER BY order_id;
            SELECT * FROM order_settlement ORDER BY settlement_id;
            SELECT * FROM payment_record ORDER BY payment_record_id;
            SELECT * FROM payment_split ORDER BY payment_split_id;
            SELECT * FROM refund_record ORDER BY refund_record_id;
            SELECT * FROM refund_allocation ORDER BY refund_allocation_id;
            SELECT * FROM refund_request ORDER BY refund_request_id;
            SELECT * FROM coupon_instance ORDER BY coupon_instance_id;
            SELECT store_id,coupon_instance_id,customer_id,entitlement_kind,order_id,settlement_id,
                   HEX(lock_token),locked_at,lock_expires_at,ordinary_order_guard
            FROM coupon_settlement_lock ORDER BY coupon_instance_id;
            SELECT * FROM coupon_redemption ORDER BY coupon_instance_id;
            SELECT * FROM audit_log ORDER BY audit_log_id;
            SELECT idempotency_record_id,scope_kind,scope_id,actor_kind,actor_id,action_key,
                   HEX(idempotency_key),HEX(request_hash),record_state,result_object_type,result_object_id,
                   result_code,created_at,completed_at
            FROM idempotency_record ORDER BY idempotency_record_id;
            SELECT outbox_event_id,store_id,HEX(stable_event_key),event_type,subject_id,event_payload,created_at
            FROM outbox_event ORDER BY outbox_event_id;""")

    def assert_opaque_conflict(problem):
        assert problem["status"]==409 and problem["code"]=="STATE_CONFLICT"
        assert problem.get("detail")==PROVENANCE_MESSAGE and "current_version" not in problem

    first=credit(STORE,"d-audit-original","20.00","10.00",True)
    first_path=recharge_path(STORE,first)
    assert shop.get(B,first_path+"/refund-summary")["bonus_ever_used"] is False

    # Use a true cash payment stamped well before this minute. Thus the no-seconds timestamp
    # is otherwise actionable, rather than incidentally failing occurred-after-payment checks.
    _,cash,cash_body=sale("seconds","cash",1,"1.00")
    minute=datetime.now(timezone.utc).replace(second=0,microsecond=0)
    zulu=minute.isoformat(timespec="minutes").replace("+00:00","Z")
    beijing=minute.astimezone(timezone(timedelta(hours=8))).isoformat(timespec="minutes")
    state=snapshot()
    shop.write("confirmConsumptionRefund",cash,"d-audit-no-seconds-cash",{**cash_body,"refunded_at":zulu},failure=INVALID)
    shop.write("recordRechargeRefund",first_path+"/refunds","d-audit-no-seconds-top",recharge_body(STORE,beijing),failure=INVALID)
    assert snapshot()==state
    shop.write("confirmConsumptionRefund",cash,"d-audit-has-seconds-cash",{
        **cash_body,"refunded_at":minute.isoformat(timespec="seconds").replace("+00:00","Z")},want=201)

    # Actual original wallet payment takes 20 principal + 10 bonus. Real full original
    # reversal restores both and leaves immutable payment_split and refund_allocation facts.
    payment,confirm,body=sale("paired","wallet",3,"30.00")
    receipt=shop.write("confirmConsumptionRefund",confirm,"d-audit-confirm-paired",body,want=201)
    refund=int(receipt["refund_record_id"])
    assert shop.get(B,first_path+"/refund-summary")["bonus_ever_used"] is True
    assert sql(f"""SELECT p.wallet_principal_part,p.wallet_bonus_part,a.principal_refund,a.bonus_refund
        FROM payment_split p JOIN refund_allocation a USING(store_id,settlement_id,payment_split_id)
        WHERE p.store_id={int(STORE)} AND p.payment_record_id={int(payment)} AND a.refund_record_id={refund}""")=="20.00\t10.00\t20.00\t10.00"
    # Unrelated same-wallet payment has complete local evidence. Its confirmation must still
    # fail closed if the same wallet's historical debit/credit business facts cannot be proven.
    _,other_refund,other_body=sale("independent","wallet",1,"1.00")

    customer=shop.write("createLocalCustomer","/staff/customers","d-audit-isolated-customer",{
        "customer_name":"D original credit scope","customer_contact_wechat":"local synthetic fixture"},want=201)["customer_id"]
    second=credit(customer,"d-audit-second-credit","40.00","3.00",True)
    second_path=recharge_path(customer,second)
    assert shop.get(B,second_path+"/refund-summary")["max_refundable_principal"]=="40.00"

    def remove_movements(where,expected):
        # Deliberate corruption ONLY in this fresh disposable MySQL fixture. Keep the
        # authoritative payment/reversal, original recharge, cash and coupon facts intact.
        ids=sql("SELECT balance_ledger_id FROM wallet_ledger WHERE "+where+" ORDER BY balance_ledger_id").splitlines()
        assert len(ids)==expected
        predicate=f"store_id={int(STORE)} AND balance_ledger_id IN ("+",".join(str(int(i)) for i in ids)+")"
        assert sql("SELECT COUNT(*) FROM wallet_bonus_allocation WHERE "+predicate)==str(expected)
        sql("START TRANSACTION; DELETE FROM wallet_bonus_allocation WHERE "+predicate+
            "; DELETE FROM wallet_ledger WHERE "+predicate+"; COMMIT;",admin=True)

    remove_movements(f"store_id={int(STORE)} AND ((event_kind='consumption' AND fact_id={int(payment)})"
                     f" OR (event_kind='consumption_refund' AND fact_id={refund}))",2)
    # The net, including each original gift's still available 10.00, reconciles perfectly.
    assert sql(f"""SELECT w.principal_balance,w.bonus_balance,
        (SELECT SUM(principal_delta) FROM wallet_ledger l WHERE l.store_id=w.store_id AND l.wallet_account_id=w.wallet_account_id),
        (SELECT SUM(bonus_delta) FROM wallet_ledger l WHERE l.store_id=w.store_id AND l.wallet_account_id=w.wallet_account_id),
        (SELECT SUM(delta_amount) FROM wallet_bonus_allocation a WHERE a.store_id=w.store_id AND a.wallet_account_id=w.wallet_account_id)
        FROM wallet_account w WHERE w.store_id={int(STORE)} AND w.customer_id={int(STORE)}""")=="10.00\t10.00\t10.00\t10.00\t10.00"
    first_body=recharge_body(STORE)
    healthy_other=recharge_body(customer)
    state=snapshot()
    assert_opaque_conflict(shop.get(B,first_path+"/refund-summary",failure=CONFLICT))
    assert_opaque_conflict(shop.write("recordRechargeRefund",first_path+"/refunds","d-audit-pair-missing",first_body,failure=CONFLICT))
    assert_opaque_conflict(shop.write("confirmConsumptionRefund",other_refund,"d-audit-wallet-pair-missing",other_body,failure=CONFLICT))
    assert snapshot()==state

    # The second customer remains readable despite that first-wallet corruption; only
    # their own missing original credit may block them. Scope mismatches still conceal it.
    assert shop.get(B,second_path+"/refund-summary")["recharge_remaining_principal"]=="40.00"
    remove_movements(f"store_id={int(STORE)} AND event_kind='recharge' AND fact_id={int(second)}",1)
    assert sql(f"SELECT COUNT(*) FROM wallet_recharge WHERE store_id={int(STORE)} AND recharge_id={int(second)}")=="1"
    state=snapshot()
    assert_opaque_conflict(shop.get(B,second_path+"/refund-summary",failure=CONFLICT))
    assert_opaque_conflict(shop.write("recordRechargeRefund",second_path+"/refunds","d-audit-original-missing",healthy_other,failure=CONFLICT))
    shop.get(B,second_path+"/refund-summary",actor=foreign,failure=MISSING)
    shop.write("recordRechargeRefund",second_path+"/refunds","d-audit-foreign-missing",healthy_other,
               actor=foreign,failure=MISSING)
    wrong=recharge_path(STORE,second)
    shop.get(B,wrong+"/refund-summary",failure=MISSING)
    shop.write("recordRechargeRefund",wrong+"/refunds","d-audit-customer-missing",first_body,failure=MISSING)
    assert snapshot()==state
    print("PASS D audit G1/G2/G3: compensated missing facts and original missing credit fail closed; no-seconds requests rejected without writes.",flush=True)


def run():
    # Each call creates and tears down its own independent, randomly named Compose project.
    from verify_m3_2_d_drafts import exercise as drafts
    from verify_m3_2_d_posting import exercise as posting
    from verify_reason_unicode import reasons
    from verify_nonblank_input import nonblank
    for name,fn,control in [("drafts",drafts,False),("posting",posting,True),
                            ("TECH-05 reason normalization",reasons,False),
                            ("TECH-05 required inputs and gift notes",nonblank,False),
                            ("source and mandatory cases",evidence,False),("real dual Vue",boarding_and_vue,False),
                            ("audit missing evidence and RFC3339",audit_refusals,False)]:
        print("Running D:",name,flush=True)
        sandbox(fn,client_probe=None,server_control=control,server_env=LOCAL)
    print("PASS M3.2-D: seven synthetic acceptance cases, audit G1/G2/G3, protected reads and writes, real dual Vue; no C2 or production activation.")


if __name__=="__main__":
    run()
