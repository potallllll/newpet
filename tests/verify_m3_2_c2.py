"""C2 synthetic-only HTTP + MySQL/Redis + actual dual Vue acceptance; never production."""
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from http.client import HTTPConnection
from secrets import token_bytes
from urllib.parse import urlsplit
from pathlib import Path
import subprocess

from c2_fixture import fact, iso, literal, timestamp, voucher
from verify_k2 import main
from verify_m3_1_b import (ABSENT, CONFLICT, INVALID, MISSING, VERSION, STORE, Shop,
                           choice, eventually, order_id, problem, race)
from verify_m3_2_d_posting import LOCAL as D_LOCAL

SETTING="NEWPET_LOCAL_SUPPLEMENT_POSTING"
LOCAL={**D_LOCAL,SETTING:"true"}
RECEIVABLE=(409,"RECEIVABLE_AMOUNT_CONFLICT")
IDEMPOTENCY=(409,"IDEMPOTENCY_CONFLICT")
UNAVAILABLE=(503,"DEPENDENCY_UNAVAILABLE")
ROOT=Path(__file__).resolve().parent.parent


def time_before(seconds):
    at=datetime.now(timezone.utc)-timedelta(seconds=seconds)
    return at.replace(microsecond=at.microsecond//1000*1000)


class C2:
    def __init__(self, base, sql):
        self.t=Shop(base,sql)
        self.sql=sql
        self.sku=self.t.create_sku("c2-original",60)["sku_id"]
        self.initial_at=time_before(600)
        self.voucher_at=self.initial_at+timedelta(seconds=60)

    def original(self,tag,actor=None,pay=True,discount=False,qty=1,split=None):
        t=self.t
        original=t.confirm(t.product_request("c2-request-"+tag,self.sku,qty),"c2-confirm-"+tag,qty,actor=actor)
        oid=order_id(original)
        if discount:
            tpl=t.write("createCouponTemplate","/owner/coupon-templates","c2-template-"+tag,{
                "coupon_name":"C2 original discount","terms":{"coupon_type":"direct_discount","discount_amount":"2.00",
                    "validity_days":7,"applicable_scope":{"business_types":["product"],"sku_ids":[self.sku]}}},want=201)["coupon_template_id"]
            t.write("recordRecharge",f"/staff/customers/{STORE}/recharges","c2-gift-"+tag,{
                "row_version":t.get("getStaffWallet",f"/staff/customers/{STORE}/wallet")["row_version"],
                "recharge_paid_amount":"5.00","recharge_bonus_amount":"0.00","wallet_note":"isolated real recharge",
                "payment_method":"cash","occurred_at":iso(self.initial_at),
                "recharge_bonus_coupon_items":[{"coupon_template_id":tpl,"coupon_grant_quantity":1}]},want=201)
            coupon=self.sql(f"SELECT coupon_instance_id FROM coupon_instance WHERE coupon_template_id={int(tpl)}")
            locked=t.write("lockSettlementCoupon",t.settlement(original)+"/coupon-lock","c2-lock-"+tag,{
                 "order_amount_version":original["order_amount_version"],"coupon_instance_id":coupon},method="PUT")
            assert locked["settlement"]["final_receivable_amount"]=="8.00"
            opts={"fields":{"coupon_lock_token":locked["coupon_lock_token"]}}
        else:
            opts={}
        if pay:
            settled=t.payment(t.staff_order(oid),"c2-pay-"+tag,when=iso(self.initial_at),actor=actor,split=split,**opts)
            assert settled["settlement"]["settlement_status"]=="paid"
            oid=settled["settlement"]["order_id"]
        original=t.staff_order(oid)
        return oid,original["settlements"][0]["settlement_id"]

    def snapshot(self,order,batch):
        return self.sql(f"""SELECT
          order_amount_version,order_status,order_performance_staff_id,
          (SELECT COUNT(*) FROM payment_record WHERE order_id={int(order)}),
          (SELECT COALESCE(SUM(total_payment_amount),0) FROM payment_record WHERE order_id={int(order)}),
          (SELECT COUNT(*) FROM payment_split WHERE settlement_id={int(batch)}),
          (SELECT COUNT(*) FROM refund_record WHERE order_id={int(order)}),
          (SELECT COUNT(*) FROM refund_allocation WHERE settlement_id={int(batch)}),
          (SELECT COUNT(*) FROM audit_log WHERE action_key='payment.supplement'),
          (SELECT COUNT(*) FROM idempotency_record WHERE action_key='payment.supplement.{int(batch)}'),
          (SELECT COUNT(*) FROM wallet_ledger),
          (SELECT COUNT(*) FROM inventory_movement),
          (SELECT COUNT(*) FROM coupon_redemption)
          FROM consumption_order WHERE order_id={int(order)}""")

    def immutable(self,order,batch):
        """Explicitly preserve money/receipt metadata, coupon state and inventory, not just row counts."""
        return self.sql(f"""SELECT
          CAST(s.settlement_id AS CHAR),s.final_receivable_amount,s.original_receivable_amount,s.settled_at,
          s.settlement_status,s.is_on_hold,s.order_held_at,s.order_hold_released_at,
          p.payment_record_id,p.total_payment_amount,p.payment_occurred_at,p.payment_confirmed_at,
          p.payment_confirmed_by_staff_id,x.payment_split_id,x.payment_amount,x.payment_method,
          (SELECT COUNT(*) FROM inventory_movement WHERE sku_id={int(self.sku)}),
          (SELECT COALESCE(GROUP_CONCAT(coupon_instance_id),'-') FROM coupon_redemption WHERE order_id={int(order)}),
          (SELECT COUNT(*) FROM wallet_ledger)
          FROM order_settlement s JOIN payment_record p USING (store_id,order_id,settlement_id)
          JOIN payment_split x USING (payment_record_id,store_id,settlement_id)
          WHERE s.order_id={int(order)} AND s.settlement_id={int(batch)} AND p.record_kind='initial_settlement'
          ORDER BY x.payment_split_id""")

    def receipt(self,order,batch,tag,amount="3.00",when=None,**extra):
        return voucher(self.sql,store=STORE,staff=STORE,order=order,settlement=batch,
            code="c2-local-"+tag,amount=amount,when=when or self.voucher_at,**extra)

    def receivable(self,order,batch,tag,verified="18.00",**extra):
        ref="c2-local-fact-"+tag
        locked=self.settlement(order,batch)["final_receivable_amount"]
        row=fact(self.sql,store=STORE,staff=STORE,order=order,settlement=batch,
                 ref=ref,locked=locked,verified=verified,**extra)
        return ref,row

    def settlement(self,order,batch):
        return self.t.get("getStaffSettlement",f"/staff/orders/{order}/settlements/{batch}")

    def submit(self,order,batch,tag,data,**kw):
        return self.t.write("recordSupplement",f"/staff/orders/{order}/settlements/{batch}/supplements",
                            "c2-supplement-"+tag,data,want=201,**kw)

    def body(self,order,batch,ref,proof,amount="3.00",when=None):
        return {"order_amount_version":self.settlement(order,batch)["order_amount_version"],
            "verified_fact_ref":ref,"payment_occurred_at":iso(when or self.voucher_at),
            "payment_splits":[{"payment_method":"cash","payment_amount":amount,"external_collection_id":proof}],
            "audit_reason":None}

    def summary(self,order,batch,**checks):
        return self.t.get("getStaffSettlementRefundSummary",f"/staff/orders/{order}/settlements/{batch}/refund-summary",**checks)

    def refund(self,order,batch,tag,method,amount,when=None,**checks):
        prefix=f"/staff/orders/{order}/settlements/{batch}/refund-requests"
        current=self.settlement(order,batch)["order_amount_version"]
        draft=self.t.write("createRefundRequest",prefix,"c2-draft-"+tag,
             {"order_amount_version":current,"refund_allocations":[{"refund_method":method,"refund_method_amount":amount}]},want=201)
        return self.t.write("confirmConsumptionRefund",prefix+"/"+draft["refund_request_id"]+"/confirm","c2-refund-"+tag,{
            "order_amount_version":current,"refund_request_version":draft["refund_request_version"],
            "refunded_at":iso(when or time_before(1)), "refund_reason":"verified synthetic receipt"},want=201,**checks)


def write_free_rejections(base,sql):
    # These exact HTTP/status pairs let the client correct a fresh first send.
    # Any surviving ledger, order version, audit or idempotency change fails.
    c=C2(base,sql)
    order,batch=c.original("first-rejection")
    ref,_=c.receivable(order,batch,"first-rejection")
    receipt=c.receipt(order,batch,"first-rejection")
    large=c.receipt(order,batch,"first-rejection-large",amount="9.00")
    request=c.body(order,batch,ref,receipt)
    immutable=c.immutable(order,batch)
    confirmed=c.settlement(order,batch)
    for tag,body,expected in [
        ("invalid",request|{"payment_occurred_at":None},INVALID),
        ("stale",request|{"order_amount_version":str(int(request["order_amount_version"])+1)},VERSION),
        ("over-cap",c.body(order,batch,ref,large,amount="9.00"),RECEIVABLE),
    ]:
        snapshot=c.snapshot(order,batch)
        c.submit(order,batch,"first-rejection-"+tag,body,failure=expected)
        assert c.snapshot(order,batch)==snapshot, tag
        assert c.immutable(order,batch)==immutable and c.settlement(order,batch)==confirmed, tag
    pending,pending_batch=c.original("first-rejection-pending",pay=False)
    p_ref,_=c.receivable(pending,pending_batch,"first-rejection-pending")
    p_receipt=c.receipt(pending,pending_batch,"first-rejection-pending")
    pending_original=c.settlement(pending,pending_batch)
    snapshot=c.snapshot(pending,pending_batch)
    assert pending_original["settlement_status"]!="paid"
    c.submit(pending,pending_batch,"first-rejection-state",
             c.body(pending,pending_batch,p_ref,p_receipt),failure=CONFLICT)
    assert c.snapshot(pending,pending_batch)==snapshot
    assert c.settlement(pending,pending_batch)==pending_original
    # Use the exact same transport key without the Shop helper's fixture prefix.
    transport_key="c2-fixture-first-rejection-corrected"
    endpoint=f"/staff/orders/{order}/settlements/{batch}/supplements"
    corrected=c.t.api("recordSupplement","POST",endpoint,**c.t.owner,key=transport_key,body=request,want=201)
    assert corrected["settlement"]["paid_amount"]=="13.00"
    assert c.t.api("recordSupplement","POST",endpoint,**c.t.owner,key=transport_key,body=request,want=201)==corrected
    assert sql(f"""SELECT COUNT(*) FROM payment_record
              WHERE settlement_id={int(batch)} AND record_kind='supplement_collection'""")=="1"
    print("PASS actual C2 400 INVALID_REQUEST, 409 VERSION_CONFLICT, 409 RECEIVABLE_AMOUNT_CONFLICT "
          "and 409 STATE_CONFLICT each leave every covered financial snapshot unchanged; corrected submission "
          "and its original-key replay leave exactly one supplement.",flush=True)

    # Exercise the local fixture's actual Redis rate counter using only the same
    # previously settled receipt. Every 201 is a replay, no new payment can occur.
    origin=urlsplit(base)
    conn=HTTPConnection(origin.hostname,origin.port,timeout=10)
    header={"Content-Type":"application/json","X-Miniapp-Client":"staff",
            "Authorization":"Bearer "+c.t.owner["token"],"Idempotency-Key":transport_key}
    unchanged=c.snapshot(order,batch)
    try:
        for _ in range(61):
            conn.request("POST",origin.path+endpoint,json.dumps(request),header)
            answer=conn.getresponse()
            packet=json.load(answer)
            if answer.status==429:
                assert packet["code"]=="TOO_MANY_REQUESTS"
                assert packet["status"]==429 and packet["request_id"]==answer.getheader("X-Request-ID")
                assert 1<=int(answer.getheader("Retry-After"))<=60
                break
            assert answer.status==201 and packet["data"]==corrected,(answer.status,packet.get("code"))
        else:
            raise AssertionError("C2 fixture did not observe a real Redis-backed HTTP 429")
    finally:
        conn.close()
    assert c.snapshot(order,batch)==unchanged
    print("PASS original-key replays through the real Redis rate gate produce HTTP 429 and Retry-After without a second receipt.",flush=True)


def synthetic_cash(base,sql):
    c=C2(base,sql)
    t=c.t
    clerk,clerk_id=t.staff("join")
    store_b,foreign=t.other()
    actor_b=t.get("getSessionContext","/auth/session",actor=foreign)["staff_context"]["staff_id"]
    o,s=c.original("coupon",discount=True)
    base_paid=c.settlement(o,s)
    assert (base_paid["final_receivable_amount"],base_paid["paid_amount"])==("8.00","8.00")
    assert t.stock(c.sku)==(59,0,59)
    other,other_batch=c.original("second")
    other_ref,_=c.receivable(other,other_batch,"second")
    other_proof=c.receipt(other,other_batch,"second")
    ref,fact_id=c.receivable(o,s,"coupon",verified="14.00")
    receipt=c.receipt(o,s,"receipt")
    no_binding=c.receipt(o,s,"no-binding",binding=False)
    wrong_time=c.voucher_at+timedelta(milliseconds=1)
    first_payment=sql(f"SELECT payment_record_id FROM payment_record WHERE settlement_id={int(s)}")
    old_receipt=c.receipt(o,s,"recorded-cash-not-supplement",receipt_role="initial_settlement",initial_id=first_payment)
    no_sale_match=c.receipt(o,s,"not-proved-as-unbooked",receipt_role=None)
    other_first=sql(f"SELECT payment_record_id FROM payment_record WHERE settlement_id={int(other_batch)}")
    wrong_sale=c.receipt(o,s,"initial-id-is-another-order",initial_id=other_first)

    other_store_voucher=voucher(sql,store=store_b,order=o,settlement=s,staff=actor_b,
               code="c2-local-foreign-identity",amount="3.00",when=c.voucher_at)
    body=c.body(o,s,ref,receipt)
    split=body["payment_splits"][0]
    before=c.snapshot(o,s)
    stable=c.immutable(o,s)
    for key in ("verified_fact_ref","payment_splits","payment_occurred_at","order_amount_version"):
        c.submit(o,s,"null-"+key,body|{key:None},failure=INVALID)
    for bad in ["wallet","wechat","alipay","other"]:
        c.submit(o,s,"reject-"+bad,body|{"payment_splits":[split|{"payment_method":bad}]},failure=INVALID)
    for tag,obj in [
        ("no-external-id",{"payment_splits":[{k:v for k,v in split.items() if k!="external_collection_id"}]}),
        ("null-external-id",{"payment_splits":[split|{"external_collection_id":None}]}),
        ("wrapped-proof",{"payment_splits":[split,split]}),
        ("amount-with-precision",{"payment_splits":[split|{"payment_amount":"3.001"}]}),
        ("omitted-seconds",{"payment_occurred_at":"2026-01-17T10:30+08:00"}),
        ("fabricated-source",{"verified_receivable_amount":"80.00"}),
    ]:
        c.submit(o,s,tag,body|obj,failure=INVALID)
    c.submit(o,s,"missing-source",body|{"verified_fact_ref":"nonexistent-approved-ref"},failure=CONFLICT)
    c.submit(o,s,"same-store-foreign-batch-fact",body|{"verified_fact_ref":other_ref},failure=CONFLICT)
    for tag,p in [("same-store-foreign-batch-receipt",other_proof),("unbound-amount-row",no_binding),
                  ("wrong-store-receipt",other_store_voucher),("digit-that-is-not-a-voucher",ABSENT),
                  ("real-initial-receipt-already-booked",old_receipt),("no-proof-not-booked",no_sale_match),
                  ("wrong-initial-payment-linked",wrong_sale)]:
        c.submit(o,s,tag,body|{"payment_splits":[split|{"external_collection_id":p}]},failure=CONFLICT)
    c.submit(o,s,"split-voucher",body|{"payment_splits":[split|{"payment_amount":"2.00"}]},failure=CONFLICT)
    c.submit(o,s,"not-actual-time",body|{"payment_occurred_at":iso(wrong_time)},failure=CONFLICT)
    c.submit(o,s,"future",body|{"payment_occurred_at":iso(time_before(-600))},failure=INVALID)
    c.submit(o,s,"version-changed",body|{"order_amount_version":str(int(body["order_amount_version"])+1)},failure=VERSION)
    offsite=c.submit(o,s,"other-store",body,actor=foreign,failure=MISSING)
    assert problem(offsite)==problem(c.submit(ABSENT,s,"unknown-original",body,actor=foreign,failure=MISSING))
    assert problem(c.submit(o,other_batch,"different-batch",body,failure=MISSING))==problem(
        c.submit(o,ABSENT,"unknown-batch",body,failure=MISSING))
    c.submit(o,s,"customer-is-not-finance",body,actor=t.customer,failure=(403,"APP_AUDIENCE_MISMATCH"))
    assert c.immutable(o,s)==stable and c.snapshot(o,s)==before

    # Test a statement failure after writing the new header inside the same transaction.
    # The fixture-only trigger denies the child split, not the successful business path.
    sql(f"""CREATE TRIGGER c2_fixture_tripwire BEFORE INSERT ON payment_split
            FOR EACH ROW SET NEW.payment_amount=IF(NEW.external_collection_id={int(receipt)},0,NEW.payment_amount)""",admin=True)
    try:
        c.submit(o,s,"tripwire",body,failure=(500,"INTERNAL_ERROR"))
    finally:
        sql("DROP TRIGGER c2_fixture_tripwire",admin=True)
    assert c.snapshot(o,s)==before and c.immutable(o,s)==stable

    # In addition to real concurrent HTTP requests, an independent SELECT ... FOR UPDATE
    # pins the original root to prove the flow waits before consuming a receipt.
    with ThreadPoolExecutor(max_workers=3) as pool:
        blocker=pool.submit(sql,f"""START TRANSACTION;
              SELECT order_id FROM consumption_order WHERE store_id={STORE} AND order_id={int(o)} FOR UPDATE;
              SELECT GET_LOCK('c2-safe-isolated-root-check',0); DO SLEEP(3); COMMIT;""")
        eventually(lambda:sql("SELECT IS_USED_LOCK('c2-safe-isolated-root-check')"),lambda x:x!="NULL",
                   "C2 fixture did not lock the original root",4)
        def issue():
            return c.submit(o,s,"same-cryptographic-request",body)
        operation=pool.submit(issue)
        duplicate=pool.submit(issue)
        # The live DB must still show zero supplement facts while the root is held.
        assert sql(f"SELECT COUNT(*) FROM payment_record WHERE settlement_id={int(s)} AND record_kind='supplement_collection'")=="0"
        first=operation.result(timeout=13)
        assert duplicate.result(timeout=13)==first
        assert blocker.done(), "supplement bypassed the root write lock"
        blocker.result(timeout=1)
    assert c.submit(o,s,"same-cryptographic-request",body)==first
    assert ("8.00","11.00")==tuple(first["settlement"][k] for k in ("final_receivable_amount","paid_amount"))
    assert c.immutable(o,s)==stable
    c.submit(o,s,"same-cryptographic-request",body|{"audit_reason":"changed body"},failure=IDEMPOTENCY)
    # A captured idempotency/audit alone does not suffice if the underlying stored
    # receipt no longer agrees. Reject instead of weakly replaying a stale success.
    damaged=int(first["payment_record_id"])
    sql(f"UPDATE payment_split SET payment_amount=2.99 WHERE payment_record_id={damaged}")
    try:
        spoiled=c.snapshot(o,s)
        c.submit(o,s,"same-cryptographic-request",body,failure=CONFLICT)
        assert spoiled==c.snapshot(o,s)
    finally:
        sql(f"UPDATE payment_split SET payment_amount=3.00 WHERE payment_record_id={damaged}")
    assert c.submit(o,s,"same-cryptographic-request",body)==first
    allocated=c.body(o,s,ref,receipt)
    c.submit(o,s,"same-receipt-another-key",allocated,failure=CONFLICT)
    c.submit(o,s,"same-cryptographic-request",allocated,actor=clerk,failure=CONFLICT)
    copied=voucher(sql,store=store_b,order=o,settlement=s,staff=actor_b,code="c2-local-globally-duplicated",
                   amount="3.00",when=c.voucher_at)
    duplicated=c.receipt(o,s,"globally-duplicated")
    assert copied!=duplicated
    c.submit(o,s,"globally-duplicated",c.body(o,s,ref,duplicated),failure=CONFLICT)
    c.submit(o,s,"dirty-snapshots-use-ref",c.body(o,s,ref,c.receipt(o,s,"five",amount="5.00"),amount="5.00"),failure=RECEIVABLE)

    # Race independent vouchers and actors for the last 3.00. Exactly one commits.
    # A latest-version retry with the losing proof still cannot overspend or change old money.
    p1,p2=(c.receipt(o,s,"compete-"+str(i)) for i in (1,2))
    a,b=c.body(o,s,ref,p1),c.body(o,s,ref,p2)
    both=race(
        lambda:choice(lambda:c.submit(o,s,"last-owner",a),{VERSION}),
        lambda:choice(lambda:c.submit(o,s,"last-clerk",b,actor=clerk),{VERSION}),
    )
    assert sum(ok for ok,_ in both)==1
    out=next(val for ok,val in both if ok)
    unused=p2 if both[0][0] else p1
    assert out["settlement"]["paid_amount"]=="14.00"
    c.submit(o,s,"losing-voucher-fresh-version",c.body(o,s,ref,unused),failure=RECEIVABLE)
    assert c.submit(o,s,"same-cryptographic-request",body)==first  # original 11.00 receipt, not a current projection
    assert c.immutable(o,s)==stable
    assert sql(f"""SELECT COUNT(*),COUNT(DISTINCT x.external_collection_id),SUM(p.total_payment_amount)
           FROM payment_record p JOIN payment_split x USING (payment_record_id,store_id,settlement_id)
           WHERE p.settlement_id={int(s)} AND p.record_kind='supplement_collection'""")=="2\t2\t6.00"
    assert sql(f"SELECT COUNT(*) FROM audit_log WHERE action_key='payment.supplement' AND object_type='payment_record'")=="2"
    assert t.customer_order(o)["order"]["paid_amount"]=="14.00"
    total=t.get("getOwnPerformance","/staff/performance/me")
    assert (total["consumption_paid"],total["recharge_paid"])==("24.00","5.00")
    clerk_total=t.get("getOwnPerformance","/staff/performance/me",actor=clerk)
    assert clerk_total["consumption_paid"]=="0.00" # original attribution, not supplemental cashier

    # Uncorrectable contract projections must not hide a bad final payment row.
    last_id=int(out["payment_record_id"])
    sql(f"UPDATE payment_record SET total_payment_amount=3.01 WHERE payment_record_id={last_id}")
    try:
        c.summary(o,s,failure=CONFLICT)
    finally:
        sql(f"UPDATE payment_record SET total_payment_amount=3.00 WHERE payment_record_id={last_id}")
    summary=c.summary(o,s)
    assert summary["channels"]==[{"payment_method":"cash","paid_amount":"14.00",
                               "refunded_amount":"0.00","remaining_refundable_amount":"14.00"}]
    refunded=c.refund(o,s,"consume-all-three","cash","14.00")
    assert refunded["settlement"]["payment_status"]=="refunded"
    assert sql(f"SELECT COUNT(*) FROM refund_allocation WHERE refund_record_id={int(refunded['refund_record_id'])}")=="3"
    assert c.summary(o,s)["total_refundable_amount"]=="0.00"
    assert c.summary(o,s)["channels"]==[{"payment_method":"cash","paid_amount":"14.00",
                                     "refunded_amount":"14.00","remaining_refundable_amount":"0.00"}]
    c.submit(o,s,"refund-cannot-generate-missing-receivable",c.body(o,s,ref,unused),failure=RECEIVABLE)
    assert c.immutable(o,s)==stable
    assert t.customer_order(o)["order"]["refund_amount"]=="14.00"
    assert t.get("getOwnPerformance","/staff/performance/me")["net_consumption"]=="10.00"
    assert c.submit(o,s,"same-cryptographic-request",body)==first # historical receipt unchanged after refunds

    # Source supersession changes eligibility for new posts, not historical prove/read/replay.
    next_ref,next_fact=c.receivable(o,s,"new-version",verified="15.00",sequence=2,predecessor=fact_id)
    try:
        c.receivable(o,s,"invalid-branch",verified="15.00",sequence=2,predecessor=fact_id)
    except RuntimeError as exc:
        assert ("Duplicate entry" in str(exc) or "1062" in str(exc)),str(exc)
    else:
        raise AssertionError("V003 accepted two successors of the same settlement fact")
    new_voucher=c.receipt(o,s,"new-evidence",amount="1.00")
    c.submit(o,s,"source-no-longer-current",c.body(o,s,ref,new_voucher,amount="1.00"),failure=CONFLICT)
    c.receivable(o,s,"withdraw-approval",verified="15.00",sequence=3,predecessor=next_fact,state="withdrawn")
    c.submit(o,s,"cannot-use-withdrawn",c.body(o,s,next_ref,new_voucher,amount="1.00"),failure=CONFLICT)
    assert c.summary(o,s)["channels"][0]["paid_amount"]=="14.00"
    assert c.submit(o,s,"same-cryptographic-request",body)==first
    print("PASS C2 real paid discounted original, evidence/receipt gates, atomic split rejection, root lock, "
          "cross-key and cross-actor last-capacity race, immutable receipts, three real refund splits, "
          "customer/E1 projections, withdrawn/superseded V003 and bad last header fail-closed.",flush=True)

    # The actual Vue sends one new receipt ID; the bridge delays the POST and drops replies,
    # while the independent idempotency result, amount and original are checked against MySQL.
    pending,pending_batch=c.original("pending-never-supplement",pay=False)
    p_ref,_=c.receivable(pending,pending_batch,"pending")
    p_receipt=c.receipt(pending,pending_batch,"pending")
    pending_unchanged=c.snapshot(pending,pending_batch)
    c.submit(pending,pending_batch,"not-first-settlement",c.body(pending,pending_batch,p_ref,p_receipt),failure=CONFLICT)
    assert c.snapshot(pending,pending_batch)==pending_unchanged

    vue_order,vue_batch=c.original("full-vue")
    vue_ref,_=c.receivable(vue_order,vue_batch,"vue")
    # A late entry can have an actual receipt event earlier than the first payment.
    # Its true independent evidence controls the date; input or receipt entry order does not.
    vue_when=c.initial_at-timedelta(seconds=30)
    vue_proof=c.receipt(vue_order,vue_batch,"vue",when=vue_when)
    correctable,correctable_batch=c.original("vue-correctable")
    correctable_ref,_=c.receivable(correctable,correctable_batch,"vue-correctable")
    correctable_proof=c.receipt(correctable,correctable_batch,"vue-correctable")
    large_proof=c.receipt(correctable,correctable_batch,"vue-correctable-over-cap",amount="9.00")
    fixture={"store":STORE,"order":vue_order,"settlement":vue_batch,"amount":"3.00",
             "voucher":vue_proof,"fact":vue_ref,"occurredAt":iso(vue_when),
             "correctable":{"store":STORE,"order":correctable,"settlement":correctable_batch,"amount":"3.00",
                 "voucher":correctable_proof,"fact":correctable_ref,"occurredAt":iso(c.voucher_at),
                 "tooLargeVoucher":large_proof,"tooLargeAmount":"9.00","targetStaff":clerk_id}}
    subprocess.run(["node",str(ROOT/"tests/verify_m3_2_c2_clients.cjs"),base,json.dumps(fixture)],
                   cwd=ROOT,check=True,timeout=180)
    assert sql(f"""SELECT COUNT(*),SUM(total_payment_amount)
                 FROM payment_record WHERE settlement_id={int(vue_batch)} AND record_kind='supplement_collection'""")=="1\t3.00"
    assert c.settlement(vue_order,vue_batch)["paid_amount"]=="13.00"
    assert c.settlement(correctable,correctable_batch)["paid_amount"]=="13.00"
    assert sql(f"""SELECT COUNT(*),SUM(p.total_payment_amount),
                   SUM(x.external_collection_id={int(correctable_proof)}),
                   SUM(x.external_collection_id={int(large_proof)})
             FROM payment_record p JOIN payment_split x USING (store_id,settlement_id,payment_record_id)
             WHERE p.settlement_id={int(correctable_batch)} AND p.record_kind='supplement_collection'""")=="1\t3.00\t1\t0"
    assert sql(f"""SELECT COUNT(*) FROM idempotency_record
             WHERE action_key='payment.supplement.{int(correctable_batch)}'""")=="1"
    assert sql(f"""SELECT COUNT(*) FROM audit_log a JOIN payment_record p
               ON a.object_id=CAST(p.payment_record_id AS CHAR) AND a.store_id=p.store_id
             WHERE a.action_key='payment.supplement' AND a.object_type='payment_record'
               AND p.settlement_id={int(correctable_batch)}""")=="1"
    assert sql(f"""SELECT SUM(p.record_kind='supplement_collection' AND p.payment_occurred_at < i.payment_occurred_at)
              FROM payment_record p JOIN payment_record i USING(settlement_id)
              WHERE p.settlement_id={int(vue_batch)} AND i.record_kind='initial_settlement'""")=="1"


def closed_gates(base,sql,restart):
    c=C2(base,sql)
    t=c.t
    order,batch=c.original("closed")
    ref,_=c.receivable(order,batch,"closed")
    proof=c.receipt(order,batch,"closed")
    request=c.body(order,batch,ref,proof)
    original=c.snapshot(order,batch)

    # An inherited stable ephemeral session key only keeps the local fixture login
    # valid while configuration changes. The endpoint is called, not a mocked method.
    for tag, override in [
        ("default", {SETTING:""}),
        ("explicit-off", {SETTING:"false"}),
        ("not-synthetic-auth", {"NEWPET_MOCK_AUTH_ENABLED":"false"}),
        ("not-local-auth-env", {"NEWPET_MOCK_AUTH_ENABLED":"false","NEWPET_AUTH_ENVIRONMENT":"integration"}),
        ("prod", {"SPRING_PROFILES_ACTIVE":"local,prod","NEWPET_MOCK_AUTH_ENABLED":"false"}),
        ("production", {"SPRING_PROFILES_ACTIVE":"local,production","NEWPET_MOCK_AUTH_ENABLED":"false"}),
    ]:
        restart(overrides=override)
        c.submit(order,batch,"closed-"+tag,request,failure=UNAVAILABLE)
        assert c.snapshot(order,batch)==original
    for prod_name in ("prod","production"):
        try:
            restart(overrides={"SPRING_PROFILES_ACTIVE":"local,"+prod_name})
        except RuntimeError as boot:
            assert "Synthetic authentication requires the local profile and local auth environment" in str(boot)
        else:
            raise AssertionError("production + synthetic auth unexpectedly started")
    restart()
    # DB-side stop condition: a valid session + effective staff membership alone do not
    # prove this is the synthetic fixture identity. No provider/channel traffic is needed.
    sql("""UPDATE wechat_binding SET openid='fake-real-provider-identity'
        WHERE appid='YOUR_UNIFIED_APPID' AND openid='newpet-k1-owner'""")
    try:
        c.submit(order,batch,"not-synthetic-user",request,failure=(403,"ACTION_FORBIDDEN"))
    finally:
        sql("""UPDATE wechat_binding SET openid='newpet-k1-owner'
            WHERE appid='YOUR_UNIFIED_APPID' AND openid='fake-real-provider-identity'""")
    assert c.snapshot(order,batch)==original
    # Keep the app bound to localhost only. A different (unapproved) transport peer
    # cannot be changed via a forwarded address claim; no port is opened outside localhost.
    origin=urlsplit(base)
    conn=HTTPConnection(origin.hostname,origin.port,timeout=10,source_address=("127.0.0.2",0))
    try:
        conn.request("POST",origin.path+f"/staff/orders/{order}/settlements/{batch}/supplements",
                     body=json.dumps(request),headers={"Content-Type":"application/json","X-Miniapp-Client":"staff",
                     "Authorization":"Bearer "+t.owner["token"],"Idempotency-Key":"c2-untrusted-peer",
                     "X-Forwarded-For":"127.0.0.1","Forwarded":"for=127.0.0.1"})
        answer=conn.getresponse()
        assert (answer.status,json.load(answer)["code"])==UNAVAILABLE
    finally:
        conn.close()
    assert c.snapshot(order,batch)==original
    assert c.submit(order,batch,"allowed-control",request)["settlement"]["paid_amount"]=="13.00"
    print("PASS C2 actual default/off/mock-off/non-local/prod/production gates, synthetic identity and actual peer binding.",flush=True)


def historical_payment(sql, *, order, batch, ref, at, total, tenders):
    """Only D refund tests arrange pre-existing multi-channel history; no test HTTP writer."""
    statements=[f"""INSERT INTO payment_record(store_id,order_id,settlement_id,customer_id,record_kind,
        total_payment_amount,payment_occurred_at,payment_confirmed_at,payment_confirmed_by_staff_id,verified_fact_ref)
      VALUES({STORE},{int(order)},{int(batch)},{STORE},'supplement_collection',{literal(total)},{literal(timestamp(at))},
             {literal(timestamp(at))},{STORE},{literal(ref)})""", "SET @payment=LAST_INSERT_ID()"]
    for slot,data in enumerate(tenders,1):
        method, amount, evidence, wallet = data
        if wallet is None:
            eid=int(evidence)
            statements.append(f"""INSERT INTO payment_split(store_id,settlement_id,payment_record_id,customer_id,
                    split_slot,payment_method,payment_amount,external_collection_id)
                VALUES({STORE},{int(batch)},@payment,{STORE},{slot},{literal(method)},{literal(amount)},{eid})""")
        else:
            rid,principal,bonus,before_p,before_b=wallet
            statements.extend([
                f"SET @wallet=(SELECT wallet_account_id FROM wallet_account WHERE store_id={STORE} AND customer_id={STORE})",
                f"""INSERT INTO payment_split(store_id,settlement_id,payment_record_id,customer_id,split_slot,payment_method,
                  payment_amount,wallet_account_id,wallet_principal_part,wallet_bonus_part)
                  VALUES({STORE},{int(batch)},@payment,{STORE},{slot},'wallet',{literal(amount)},@wallet,{literal(principal)},{literal(bonus)})""",
                f"""INSERT INTO wallet_ledger(store_id,wallet_account_id,event_kind,fact_id,principal_before,bonus_before,
                   principal_delta,bonus_delta,occurred_at,created_at) VALUES({STORE},@wallet,'consumption',@payment,
                    {literal(before_p)},{literal(before_b)},-{literal(principal)},-{literal(bonus)},
                    {literal(timestamp(at))},UTC_TIMESTAMP(3))""",
                f"""INSERT INTO wallet_bonus_allocation(store_id,wallet_account_id,recharge_id,balance_ledger_id,delta_amount)
                   VALUES({STORE},@wallet,{int(rid)},LAST_INSERT_ID(),-{literal(bonus)})""",
                f"""UPDATE wallet_account SET principal_balance=principal_balance-{literal(principal)},
                      bonus_balance=bonus_balance-{literal(bonus)},row_version=row_version+1 WHERE wallet_account_id=@wallet""",
            ])
    return sql("START TRANSACTION;\n"+";\n".join(statements)+";\nSELECT @payment;\nCOMMIT;")


def d_mixed(base,sql):
    c=C2(base,sql)
    t=c.t
    # Literal approved Shanghai time example, away from the server's actual clock midnight.
    china=timezone(timedelta(hours=8))
    sample_day=(datetime.now(china)-timedelta(days=2)).replace(hour=10,minute=0,second=0,microsecond=0)
    c.initial_at=sample_day
    c.voucher_at=sample_day+timedelta(hours=4)
    earlier=sample_day+timedelta(hours=3)
    order,batch=c.original("mixed-D",qty=3)
    assert c.settlement(order,batch)["paid_amount"]=="30.00"
    prefix=f"/staff/customers/{STORE}"
    wallet=lambda:t.get("getStaffWallet",prefix+"/wallet")
    def recharge(tag,p,b):
        return t.write("recordRecharge",prefix+"/recharges","c2-d-"+tag,{
            "row_version":wallet()["row_version"],"recharge_paid_amount":p,
            "recharge_bonus_amount":b,"wallet_note":"C2 disposable D fixture",
            "payment_method":"cash","occurred_at":iso(sample_day-timedelta(days=1))},want=201)["recharge_id"]
    gift1=recharge("gift-one","3.00","5.00")
    gift2=recharge("gift-two","2.00","5.00")
    ref,_=c.receivable(order,batch,"mixed-D",verified="55.00")
    ec1=c.receipt(order,batch,"D-cash-first".lower(),amount="10.00")
    ec2=c.receipt(order,batch,"D-wechat-late".lower(),amount="5.00",method="wechat",
                  when=c.voucher_at+timedelta(minutes=10))
    p1=historical_payment(sql,order=order,batch=batch,ref=ref,at=c.voucher_at,total="16.00",
                          tenders=[("cash","10.00",ec1,None),("wallet","6.00",None,(gift1,"2.00","4.00","5.00","10.00"))])
    p2=historical_payment(sql,order=order,batch=batch,ref=ref,at=c.voucher_at+timedelta(minutes=10),total="9.00",
                          tenders=[("wechat","5.00",ec2,None),("wallet","4.00",None,(gift2,"3.00","1.00","3.00","6.00"))])
    assert p1.isdigit() and p2.isdigit()
    assert (wallet()["principal_balance"],wallet()["bonus_balance"])==("0.00","5.00")
    assert t.customer_order(order)["order"]["paid_amount"]=="55.00"
    aggregate=lambda:{row["payment_method"]:row for row in c.summary(order,batch)["channels"]}
    assert {m:x["paid_amount"] for m,x in aggregate().items()}=={"cash":"40.00","wallet":"10.00","wechat":"5.00"}
    first=c.refund(order,batch,"mixed-D-old-remains","cash","10.00",when=sample_day+timedelta(hours=1))
    assert first["settlement"]["refund_amount"]=="10.00"
    assets=wallet()
    fail=c.refund(order,batch,"mixed-D-only-draft","cash","25.00",when=earlier,failure=INVALID)
    assert fail["code"]=="INVALID_REQUEST" and wallet()==assets
    assert sql(f"SELECT COUNT(*) FROM refund_record WHERE settlement_id={int(batch)}")=="1"
    # The failed confirmation leaves a draft; close it through the real route before
    # testing the smaller amount that uses only the earlier split.
    path=t.settlement(t.staff_order(order))+"/refund-requests"
    draft=t.get("getCurrentRefundRequest",path)
    t.write("closeRefundRequest",path+"/"+draft["refund_request_id"]+"/close","c2-close-rejected-time",
            {"order_amount_version":c.settlement(order,batch)["order_amount_version"],"refund_request_version":draft["refund_request_version"]})
    second=c.refund(order,batch,"mixed-D-earlier-is-enough","cash","20.00",when=earlier)
    assert second["settlement"]["refund_amount"]=="30.00"
    exact=c.refund(order,batch,"mixed-D-equal-admissible","cash","10.00",when=c.voucher_at)
    assert exact["settlement"]["refund_amount"]=="40.00"
    assert aggregate()["cash"]["remaining_refundable_amount"]=="0.00"
    wallet_five=c.refund(order,batch,"mixed-D-any-principal-first","wallet","5.00",when=time_before(1))
    wallet_fact=int(wallet_five["refund_record_id"])
    wallet_parts=sql(f"""SELECT x.payment_record_id,a.principal_refund,a.bonus_refund
            FROM refund_allocation a JOIN payment_split x USING(payment_split_id)
            WHERE a.refund_record_id={wallet_fact} ORDER BY x.payment_record_id""")
    assert wallet_parts==f"{p1}\t2.00\t0.00\n{p2}\t3.00\t0.00",wallet_parts
    assert (wallet()["principal_balance"],wallet()["bonus_balance"])==("5.00","5.00")
    wallet_rest=c.refund(order,batch,"mixed-D-bonus-back-to-source","wallet","5.00",when=time_before(1))
    assert sql(f"""SELECT a.recharge_id,a.delta_amount FROM wallet_bonus_allocation a
      JOIN wallet_ledger l USING(balance_ledger_id) WHERE l.event_kind='consumption_refund'
        AND l.fact_id={int(wallet_rest['refund_record_id'])} ORDER BY a.recharge_id""")==f"{gift1}\t4.00\n{gift2}\t1.00"
    c.refund(order,batch,"mixed-D-original-wechat","wechat","5.00",when=time_before(1))
    assert (wallet()["principal_balance"],wallet()["bonus_balance"])==("5.00","10.00")
    assert t.customer_order(order)["order"]["payment_status"]=="refunded"
    assert sum(Decimal(x["refund_amount"]) for x in t.customer_order(order)["settlements"])==Decimal("55.00")
    assert list(aggregate())==["wallet","wechat","cash"]
    assert all(x["remaining_refundable_amount"]=="0.00" for x in aggregate().values())
    assert t.get("getOwnPerformance","/staff/performance/me")["net_consumption"]=="0.00"
    print("PASS D full history: 1 actual first settlement + 2 historical fixture receipts; two debit provenance "
          "edges; mixed channel aggregation, exact time and no partial post on early refund; principal-first "
          "across independent wallet portions; gifts restored to original sources, original customer and E1.",flush=True)


if __name__=="__main__":
    for name,scenario,control,options in [
        ("first-send write-free refusals and corrected submission",write_free_rejections,False,LOCAL),
        ("cash/C2 plus real staff/customer Vue",synthetic_cash,False,LOCAL),
        ("historical D multi-channel consumption refunds",d_mixed,False,LOCAL),
        ("independent backend write closures",closed_gates,True,{
            **LOCAL,"NEWPET_AUTH_KEY":b64encode(token_bytes(32)).decode(),
            "NEWPET_SESSION_EPOCH":b64encode(token_bytes(16)).decode()}),
    ]:
        print("Running C2:",name,flush=True)
        main(scenario,client_probe=None,server_control=control,server_env=options)
    print("PASS C2 scoped disposable local evidence only. No production rollout or M4.")
