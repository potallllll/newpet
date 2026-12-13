"""M3.2-E1 only: four performance operations on the released D baseline.
Each case uses a fresh localhost DB, Redis and real HTTP. Actual miniapp Vue components are mandatory.
SQL is limited to isolated lifecycle/evidence fixtures and verification; no ledger or payment is forged.
No E2, C2, historical repair/backfill, production writes, or full E milestone is certified.
"""
import json
from pathlib import Path
import subprocess
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from verify_k2 import main
from verify_m3_1_b import Shop, order_id, race, STORE, ABSENT, INVALID, MISSING, CONFLICT, VERSION, problem
from verify_m3_2_d_posting import LOCAL

CHINA = timezone(timedelta(hours=8))
ZERO = dict(consumption_paid="0.00", consumption_refunded="0.00",
            net_consumption="0.00", recharge_paid="0.00")


def financial(base, sql):
    shop = Shop(base, sql)
    seller, seller_id = shop.staff("join")
    receiver, receiver_id = shop.staff("join-2")
    _, foreign = shop.other()
    # Local midnight and one millisecond before it are on different Shanghai business dates.
    today = datetime.now(CHINA).replace(hour=0,minute=0,second=0,microsecond=0)
    pay_day, partial_day = today - timedelta(days=2), today - timedelta(days=1)
    third_day = pay_day - timedelta(milliseconds=1)
    sale_sku = shop.create_sku("e1-real-cashier", 12)["sku_id"]
    original = shop.product_request("e1-original", sale_sku, 10)
    oid = order_id(original)

    def total(*, actor=None, owner=False, staff=None, day=None, **bounds):
        items = dict(bounds)
        if staff:
            items["staff_id"] = staff
        if day:
            items["date_from"] = items["date_to"] = day.date().isoformat()
        return shop.get("getStorePerformance" if owner else "getOwnPerformance",
                        ("/owner/performance" if owner else "/staff/performance/me")
                        + "?" + urlencode(items), actor=actor)

    def expect(paid="0.00", refund="0.00", net="0.00", recharge="0.00", **query):
        assert total(**query) == dict(consumption_paid=paid, consumption_refunded=refund,
                                     net_consumption=net,recharge_paid=recharge), (query,total(**query))

    def original_balance():
        return shop.get("getStaffWallet", f"/staff/customers/{STORE}/wallet")

    def recharge():
        template = shop.write("createCouponTemplate","/owner/coupon-templates","e1-gift-terms",{
            "coupon_name":"E integration gift","terms":{"coupon_type":"direct_discount","discount_amount":"5.00",
                "validity_days":7,"applicable_scope":{"business_types":["product"],"sku_ids":[sale_sku]}}},
            want=201)["coupon_template_id"]
        return shop.write("recordRecharge",f"/staff/customers/{STORE}/recharges","e1-original-recharge",{
            "row_version":original_balance()["row_version"],"recharge_paid_amount":"40.00",
            "recharge_bonus_amount":"20.00","recharge_bonus_coupon_items":[{"coupon_template_id":template,"coupon_grant_quantity":1}],
            "wallet_note":"Local E synthetic cash and bonus","payment_method":"cash","occurred_at":third_day.isoformat()},want=201)

    def allocations(*pairs):
        return [{"refund_method":m,"refund_method_amount":amount} for m,amount in pairs]

    def make_draft(tag, parts, who, **kw):
        latest = shop.staff_order(oid)
        return shop.write("createRefundRequest",draft_path,"e1-draft-"+tag,{
            "order_amount_version":latest["order_amount_version"],"refund_allocations":parts},
            actor=who,want=201,**kw)

    def request_confirm(draft, occurred):
        latest = shop.staff_order(oid)
        return (f"{draft_path}/{draft['refund_request_id']}/confirm",{
            "order_amount_version":latest["order_amount_version"],
            "refund_request_version":draft["refund_request_version"],"refund_reason":"Verified local synthetic tender",
            "refunded_at":occurred.isoformat(timespec="milliseconds")})

    def confirm(tag, request, who, **kw):
        endpoint, body = request
        return shop.write("confirmConsumptionRefund",endpoint,"e1-confirm-"+tag,body,
                          actor=who,want=201,**kw)

    def own_orders(who):
        return shop.get("listOwnPerformanceOrders","/staff/performance/me/orders",actor=who)["items"]

    r = recharge()
    rid = r["recharge_id"]
    coupon = sql(f"SELECT coupon_instance_id FROM coupon_instance WHERE store_id={STORE} AND source_recharge_id={int(rid)}")
    assert coupon.isdigit()
    confirmed = shop.confirm(original,"e1-confirm-order",10,staff=seller_id,actor=seller)
    endpoint = shop.settlement(confirmed)
    draft_path = endpoint + "/refund-requests"
    locked = shop.write("lockSettlementCoupon",endpoint+"/coupon-lock","e1-lock-real-recharge-gift",{
        "order_amount_version":confirmed["order_amount_version"],"coupon_instance_id":coupon},method="PUT",actor=seller)
    assert locked["settlement"]["final_receivable_amount"]=="95.00"
    # The owner performs checkout but the seller's attribution is independent.
    pay = shop.payment(shop.staff_order(oid),"e1-mixed-checkout",when=pay_day.isoformat(),split=[
        {"payment_method":"wallet","payment_amount":"60.00"},{"payment_method":"cash","payment_amount":"35.00"}],
        fields={"coupon_lock_token":locked["coupon_lock_token"]})
    assert shop.funds(oid)==(1,2) and pay["settlement"]["coupon_instance_id"]==coupon
    assert original_balance()["available_balance"]=="0.00"
    expect("95.00","0.00","95.00",actor=seller,date_from=pay_day.date().isoformat())
    expect(actor=seller,date_to=third_day.date().isoformat())
    expect(recharge="40.00",owner=True,staff=STORE,date_to=third_day.date().isoformat())
    expect(owner=True,staff=seller_id,day=third_day)
    expect("95.00","0.00","95.00",actor=seller,day=pay_day)
    expect(recharge="40.00",day=third_day)
    expect(actor=receiver)
    expect("95.00","0.00","95.00","40.00",owner=True)
    assert [row["order_id"] for row in own_orders(seller)]==[oid]

    # Real draft is not money. Confirm yesterday's offline return as the owner, not the seller.
    draft = make_draft("first",allocations(("cash","10.00")),shop.owner)
    expect("95.00","0.00","95.00",actor=seller)
    assert sql(f"SELECT COUNT(*) FROM refund_record WHERE order_id={int(oid)}")=="0"
    first_req = request_confirm(draft, partial_day)
    first, second = race(lambda:confirm("first",first_req,shop.owner),
                         lambda:confirm("first",first_req,shop.owner))
    assert first==second
    assert first["settlement"]["payment_status"]=="partially_refunded"
    assert first["settlement"]["refund_amount"]=="10.00"
    expect("0.00","10.00","-10.00",actor=seller,day=partial_day)
    expect("95.00","10.00","85.00",actor=seller)
    expect(recharge="40.00")
    assert shop.get("getCurrentRefundRequest",draft_path) is None

    # Reattribute after the first real refund. Both prior periods move together; the store does not.
    latest = shop.staff_order(oid)
    def accounts():
        # These original facts are immutable across attribution edits; verify full rows,
        # including amount components, timestamps and operators rather than just counts.
        tables = ("payment_record","payment_split","refund_record","refund_allocation","wallet_account",
                  "wallet_recharge","wallet_ledger","wallet_bonus_allocation","order_settlement",
                  "inventory_movement","product_sku","external_collection_evidence","coupon_redemption")
        table_list = ",".join("'"+t+"'" for t in tables)
        columns = {t: [] for t in tables}
        for entry in sql("SELECT TABLE_NAME,COLUMN_NAME FROM information_schema.columns "
                f"WHERE table_schema=DATABASE() AND table_name IN ({table_list}) ORDER BY ordinal_position").splitlines():
            table, name = entry.split("\t")
            columns[table].append(f"COALESCE(HEX(CAST(`{name}` AS BINARY)),'-')")
        assert all(columns.values())
        return sql(" UNION ALL ".join(f"SELECT '{t}' tag,SHA2(CONCAT_WS('|',{','.join(cols)}),256) digest FROM {t}"
            for t,cols in columns.items())+" ORDER BY tag,digest")
    facts_before = accounts()
    fixed = shop.write("changeOrderAttribution",f"/staff/orders/{oid}/performance-attribution","e1-transfer",{
        "order_amount_version":latest["order_amount_version"],"order_performance_staff_id":receiver_id,
        "audit_reason":None},method="PATCH",actor=seller)
    assert fixed["order_performance_staff_id"]==receiver_id and accounts()==facts_before
    assert shop.customer_order(oid)["order"]["refund_amount"]=="10.00"
    expect(actor=seller)
    expect("95.00","0.00","95.00",actor=receiver,day=pay_day)
    expect("0.00","10.00","-10.00",actor=receiver,day=partial_day)
    expect("95.00","10.00","85.00","40.00",owner=True)
    expect("95.00","10.00","85.00",owner=True,staff=receiver_id)
    expect(owner=True,staff=seller_id)
    expect("95.00","10.00","85.00",owner=True,staff=receiver_id,date_to=partial_day.date().isoformat())
    expect("0.00","10.00","-10.00",owner=True,staff=receiver_id,date_from=partial_day.date().isoformat())
    assert own_orders(seller)==[] and own_orders(receiver)[0]["paid_amount"]=="95.00"
    assert confirm("first",first_req,shop.owner)==first  # old receipt version is replayed, not another refund
    shop.get("getStorePerformance","/owner/performance",actor=seller,failure=(403,"ACTION_FORBIDDEN"))
    shop.get("getStorePerformance","/owner/performance?staff_id="+receiver_id,actor=foreign,failure=(404,"NOT_FOUND"))
    expect(owner=True,actor=foreign)

    # Original tender caps hold; nobody enters a new sale or changes the original payment amounts.
    make_draft("cash-over",allocations(("cash","25.01")),seller,failure=(422,"REFUND_LIMIT_EXCEEDED"))
    rest = make_draft("rest",allocations(("cash","25.00"),("wallet","60.00")),seller)
    expect("95.00","10.00","85.00",actor=receiver)
    actual = datetime.now(CHINA)-timedelta(milliseconds=25)
    last_req = request_confirm(rest,actual)
    last = confirm("rest",last_req,seller)  # original operator is now different from current attribution
    assert confirm("rest",last_req,seller)==last
    assert confirm("first",first_req,shop.owner)==first
    assert last["settlement"]["payment_status"]=="refunded"
    assert last["settlement"]["refund_amount"]=="95.00"
    expect("0.00","85.00","-85.00",actor=receiver,day=actual)
    expect("95.00","95.00","0.00",actor=receiver)
    expect(actor=seller)
    expect("95.00","95.00","0.00","40.00",owner=True)
    assert (original_balance()["principal_balance"],original_balance()["bonus_balance"])==("40.00","20.00")
    assert shop.customer_order(oid)["order"]["refund_amount"]=="95.00"
    assert shop.funds(oid)==(1,2)
    assert sql(f"""SELECT CONCAT_WS(',',refund_requested_amount,refund_recorded_by_staff_id)
        FROM refund_record WHERE order_id={int(oid)} ORDER BY refund_record_id""")==f"10.00,{STORE}\n85.00,{seller_id}"
    assert sql(f"""SELECT COUNT(*) FROM refund_allocation a JOIN refund_record r USING(store_id,settlement_id,refund_record_id)
                  JOIN payment_split p USING(payment_split_id) WHERE r.order_id={int(oid)}
                  AND a.refund_method=p.payment_method AND p.payment_record_id={int(pay['payment_record_id'])}""")=="3"
    assert sql(f"""SELECT principal_delta,bonus_delta FROM wallet_ledger WHERE store_id={STORE}
               AND event_kind='consumption_refund' AND fact_id={int(last['refund_record_id'])}""")=="40.00\t20.00"
    assert sql(f"SELECT COUNT(*) FROM coupon_redemption WHERE store_id={STORE} AND order_id={int(oid)}")=="1"
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE store_id={STORE} AND event_type='refund.consumption_confirmed'")=="2"
    # The checked-in UI uses the very same server and original, not a seeded Vue API double.
    here = Path(__file__).resolve().parent
    args = dict(store=STORE, order=oid, receiver=receiver_id, seller=seller_id, startedDay=third_day.date().isoformat(),
                paidDay=pay_day.date().isoformat(), partialDay=partial_day.date().isoformat(),
                lastDay=actual.date().isoformat())
    def vue_attribution_facts():
        return tuple(map(int,sql(f"""SELECT COUNT(*),
          COALESCE(SUM(action_key='order.change_attribution' AND actor_id={int(receiver_id)}),0),
          COALESCE(SUM(action_key='order.change_attribution' AND actor_id={STORE}),0)
          FROM audit_log
          WHERE store_id={STORE} AND object_type='consumption_order' AND object_id='{int(oid)}'
            AND action_key IN ('order.change_attribution','idempotency.noop_receipt')""").split()))
    before=vue_attribution_facts()
    subprocess.run(["node",str(here/"verify_m3_2_e1_clients.cjs"),base,json.dumps(args)],
                   cwd=here.parent,check=True,timeout=120)
    after=vue_attribution_facts()
    # One clerk transition despite dropped receipt, both 401s and successful replay.
    # An independent owner transition plus one immutable NOOP make up the other two facts.
    assert tuple(a-b for a,b in zip(after,before))==(3,1,1),(before,after)
    assert shop.funds(oid)==(1,2)
    print("PASS E1 401 audit: exactly one clerk attribution change, one subsequent owner change and one owner NOOP; original financial facts unchanged.",flush=True)

    # A second real recharge, handled by an ordinary clerk. A later real recharge
    # refund is not a negative sale, and gross handled principal is not inferred from wallet balance.
    extra = shop.write("recordRecharge",f"/staff/customers/{STORE}/recharges","e1-clerk-recharge",{
        "row_version":original_balance()["row_version"],"recharge_paid_amount":"7.00",
        "recharge_bonus_amount":"1.00","wallet_note":"isolated clerk receipt",
        "payment_method":"cash","occurred_at":actual.isoformat(timespec="milliseconds")},actor=seller,want=201)
    shop.write("recordRechargeRefund",f"/staff/customers/{STORE}/recharges/{extra['recharge_id']}/refunds",
        "e1-clerk-recharge-refund",{"row_version":original_balance()["row_version"],"returned_principal":"1.00",
        "refund_mode":"standard","wallet_change_reason":"isolated source refund",
        "occurred_at":datetime.now(CHINA).isoformat(timespec="milliseconds")},want=201)
    assert total(actor=seller,day=actual)["recharge_paid"]=="7.00"
    assert total(owner=True,staff=seller_id)["recharge_paid"]=="7.00"
    assert total(owner=True,staff=STORE)["recharge_paid"]=="40.00"
    expect("95.00","95.00","0.00","47.00",owner=True)
    print("PASS actual B/C1/D/E1: 95.00 mixed checkout, independent recharge, 10.00 partial + 85.00 remainder on original, "
          "cross-period negative net, current-employee reassignment, no duplicate facts/replay, original tender allocation and customer readback. "
          "No SQL inserted or updated any financial fact; no supplement, snack or production claims.",flush=True)


def attribution_and_lists(base,sql):
    """Real receipts and staff lifecycle. Scoped negative audit fixtures are never financial facts."""
    t=Shop(base,sql)
    former, ex=t.staff("join")
    current, cur=t.staff("join-2")
    remote, outsider=t.other()
    remote_staff=t.get("getSessionContext","/auth/session",actor=outsider)["staff_context"]["staff_id"]
    sku=t.create_sku("e1-history",30)["sku_id"]
    order_path=lambda oid:f"/staff/orders/{oid}/performance-attribution"
    def prop(oid):
        return t.staff_order(oid)["order_amount_version"]
    def change(oid,tag,target,version=None,actor=None,override=False,body=None,**checks):
        data={"order_amount_version":version if version is not None else prop(oid),"order_performance_staff_id":target}
        return t.write("changeOrderAttribution",order_path(oid),"e1-"+tag,data if body is None else body,
                method="PATCH",actor=actor,transport_patch=override,**checks)
    def list_(actor=None, failure=None, **filters):
        return t.get("listOwnPerformanceOrders","/staff/performance/me/orders?"+urlencode(filters),
                     actor=actor,failure=failure)
    def report(actor=None, failure=None, **filters):
        return t.get("getStorePerformance","/owner/performance?"+urlencode(filters),actor=actor,failure=failure)
    def ids(page):
        return [r["order_id"] for r in page["items"]]
    def non_effects(oid):
        return sql(f"""SELECT order_amount_version,COALESCE(order_performance_staff_id,'NULL'),
              (SELECT COUNT(*) FROM audit_log WHERE store_id={STORE} AND object_type='consumption_order' AND object_id='{int(oid)}'),
              (SELECT COUNT(*) FROM idempotency_record WHERE action_key='order.change_attribution.{int(oid)}')
              FROM consumption_order WHERE store_id={STORE} AND order_id={int(oid)}""")
    def reject_post(oid,data,header):
        headers={"Content-Type":"application/json","X-Miniapp-Client":"staff",
                 "Authorization":"Bearer "+t.owner["token"],"Idempotency-Key":"e1-denied-wire-method"}
        if header is not None: headers["X-HTTP-Method-Override"]=header
        req=Request(base+order_path(oid),data=json.dumps(data).encode(),method="POST",headers=headers)
        try:
            with urlopen(req,timeout=10) as response:
                raise AssertionError(("unexpected mutation route",response.status))
        except HTTPError as e:
            with e:
                assert e.code in (400,404,405),(e.code,header)

    # Before staff confirmation a customer request is unassigned, not a historical owner sale.
    pending=t.product_request("e1-no-early-credit",sku)
    pid=order_id(pending)
    assert pid not in ids(list_())
    pending_before=non_effects(pid)
    change(pid,"pending-deny",ex,actor=t.owner,failure=CONFLICT)
    assert non_effects(pid)==pending_before and t.staff_order(pid)["order_performance_staff_id"] is None

    # This real confirmation assigns the original to an ordinary employee. Another receipt
    # never earns prior ownership merely because that employee handled its money.
    orig=t.confirm(pending,"e1-staff-confirm",1,staff=ex,actor=current)
    oid=order_id(orig)
    opened=t.counter("e1-separate-receipt",sku,actor=current)
    unrelated=order_id(opened)
    t.payment(opened,"e1-actual-cashier",actor=former)
    assert sql(f"SELECT payment_confirmed_by_staff_id FROM payment_record WHERE order_id={int(unrelated)}")==ex

    v=prop(oid)
    facts=non_effects(oid)
    for key in ("order_amount_version","order_performance_staff_id"):
        change(oid,"null-"+key,cur,v,body={"order_amount_version":v,"order_performance_staff_id":cur,key:None},failure=INVALID)
    change(oid,"bad-type-reason",cur,v,body={"order_amount_version":v,"order_performance_staff_id":cur,"audit_reason":7},failure=INVALID)
    for header in (None,"PUT","patch"):
        reject_post(oid,{"order_amount_version":v,"order_performance_staff_id":cur},header)
    change(oid,"stale",cur,str(int(v)+1),failure=VERSION)
    change(oid,"not-my-order",cur,v,actor=current,failure=(403,"ACTION_FORBIDDEN"))
    for tag, target in (("absent",ABSENT),("outside",remote_staff)):
        denied=change(oid,"absent-target-"+tag,target,v,failure=MISSING)
        if tag=="absent": not_here=problem(denied)
        else: assert not_here==problem(denied)
    foreign_missing=change(oid,"not-in-this-store",remote_staff,v,actor=outsider,failure=MISSING)
    missing=change(ABSENT,"no-original",remote_staff,v,actor=outsider,failure=MISSING)
    assert problem(foreign_missing)==problem(missing)
    assert non_effects(oid)==facts

    noop_key="snapshot-noop"
    noop=change(oid,noop_key,ex,v,actor=former)
    assert noop["order_amount_version"]==v and noop["order_performance_staff_id"]==ex
    assert sql(f"SELECT COUNT(*) FROM audit_log WHERE store_id={STORE} AND object_id='{int(oid)}' AND action_key='order.change_attribution'")=="0"
    body={"order_amount_version":v,"order_performance_staff_id":cur,"audit_reason":"isolated attribution correction"}
    # Same operation through both transports; a retry does not advance, re-authorize as a
    # fresh transfer, or manufacture a second audit event.
    one,two=race(lambda:change(oid,"cross-wire",cur,v,actor=former,body=body),
                 lambda:change(oid,"cross-wire",cur,v,actor=former,override=True,body=body))
    assert one==two and one["order_amount_version"]==str(int(v)+1) and one["order_performance_staff_id"]==cur
    assert change(oid,noop_key,ex,v,actor=former,override=True,
                  body={"order_amount_version":v,"order_performance_staff_id":ex,"audit_reason":None})==noop
    change(oid,"cross-wire",ex,v,actor=former,failure=(409,"IDEMPOTENCY_CONFLICT"))
    assert sql(f"""SELECT actor_type,actor_id,old_state->>'$.order_performance_staff_id',
           new_state->>'$.order_performance_staff_id',audit_reason,audit_created_at IS NOT NULL,related_request_id<>''
           FROM audit_log WHERE store_id={STORE} AND object_type='consumption_order'
           AND object_id='{int(oid)}' AND action_key='order.change_attribution'""")==f"staff\t{ex}\t{ex}\t{cur}\tisolated attribution correction\t1\t1"
    assert change(oid,"cross-wire",cur,v,actor=former,body=body)==one

    # Held and waived originals survive in the former employee's list; an unpaid bill
    # and a waiver do not create income. Set only original opening dates/contact in the
    # disposable fixture to prove midnight boundaries, ties and the offline-only phone.
    fresh=t.confirm(t.product_request("e1-old-held",sku),"e1-old-held-confirm",1,staff=ex)
    h=order_id(fresh)
    free=t.counter("e1-complimentary",sku,amount="0.00",actor=former)
    wid=order_id(free)
    waived=t.waive(free,"e1-waive",actor=former)
    assert waived["settlement_status"]=="waived" and t.funds(wid)==(0,0)
    assert set(ids(list_(former)))=={h,wid}
    assert t.get("getOwnPerformance","/staff/performance/me",actor=former)==ZERO
    before_fix=t.staff_order(wid)
    fixed=change(wid,"waived-out",cur,actor=former,override=True)
    assert fixed["order"]["payment_status"]==before_fix["order"]["payment_status"]=="waived"
    assert t.funds(wid)==(0,0)
    change(wid,"waived-back",ex)
    day=datetime.now(CHINA).date()-timedelta(days=5)
    midnight=datetime.combine(day,datetime.min.time(),tzinfo=CHINA)
    utcstr=lambda dt:dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    # Both identical order timestamps; cursor binding must survive a new caller or different predicate.
    sql(f"UPDATE consumption_order SET created_at='{utcstr(midnight)}' WHERE order_id IN ({int(wid)},{int(h)}) AND store_id={STORE}")
    offline="+8619900000999"
    sql(f"UPDATE store_customer SET customer_contact_mobile='{offline}' WHERE store_id={STORE} AND customer_id={STORE}")
    platform=sql(f"SELECT p.verified_mobile FROM platform_user p JOIN store_customer c USING(platform_user_id) WHERE c.store_id={STORE} AND c.customer_id={STORE}")
    assert platform!=offline
    day0=day.isoformat()
    assert set(ids(list_(former,date_from=day0,date_to=day0)))=={h,wid}
    assert ids(list_(former,date_to=(day-timedelta(days=1)).isoformat()))==[]
    assert ids(list_(former,date_from=(day+timedelta(days=1)).isoformat()))==[]
    phones={"customer_mobile":offline,"customer_id":STORE,"order_type":"product","date_from":day0,"date_to":day0}
    # READ-01: either stored format and either query format return only this customer's original.
    for stored in (offline[3:], offline):
        sql(f"UPDATE store_customer SET customer_contact_mobile='{stored}' WHERE store_id={STORE} AND customer_id={STORE}")
        for query in (offline[3:], offline):
            assert ids(list_(former,**(phones|{"customer_mobile":query})))==[h]
    for updates in ({"customer_mobile":platform},{"order_type":"boarding"},{"customer_id":ABSENT}):
        assert ids(list_(former,**(phones|updates)))==[]
    expected=sorted([h,wid],key=int,reverse=True)
    pg=list_(former,limit=1,date_from=day0,date_to=day0)
    assert ids(pg)==expected[:1] and pg["next_cursor"]
    args={"limit":1,"date_from":day0,"date_to":day0,"cursor":pg["next_cursor"]}
    last=list_(former,**args)
    assert ids(last)==expected[1:] and last["next_cursor"] is None
    for who,delta in ((current,{}),(former,{"order_type":"product"}),(former,{"date_from":(day-timedelta(days=1)).isoformat()})):
        list_(who,failure=INVALID,**(args|delta))
    reversed_dates={"date_from":"2026-01-02","date_to":"2026-01-01"}
    list_(former,failure=INVALID,**reversed_dates)
    report(failure=INVALID,**reversed_dates)
    t.get("getOwnPerformance","/staff/performance/me?"+urlencode(reversed_dates),actor=former,failure=INVALID)
    for early in ("0001-01-01","1000-01-01"):
        assert report(date_from=early)==report() and report(date_to=early)==ZERO
        assert ids(list_(former,date_from=early))==ids(list_(former)) and ids(list_(former,date_to=early))==[]
    assert report(date_to="9999-12-31")==report()
    assert ids(list_(former,date_to="9999-12-31"))==ids(list_(former))
    for value in ("+02026-01-01","2026-02-30"):
        report(date_from=value,failure=INVALID)
        list_(former,date_to=value,failure=INVALID)

    # Disable/expel via the real staff lifecycle, not a handcrafted membership state.
    member_path="/owner/staff/"+ex
    v=t.get("getSessionContext","/auth/session",actor=former)["staff_context"]["row_version"]
    disabled=t.write("disableStaff",member_path+"/disable","e1-disable",{"row_version":v})
    assert sql(f"SELECT COUNT(*) FROM active_staff_membership WHERE staff_id={int(ex)}")=="0"
    list_(former,failure=(401,"SESSION_REVOKED"))
    for key in (h,wid): assert t.staff_order(key)["order_performance_staff_id"]==ex
    assert report(staff_id=ex)==ZERO
    # Only product.confirm wrote h's historical assignment; no general attribution edit
    # ever referred to h. Its confirmed top-level field is sufficient proof for an owner.
    h_version=prop(h)
    assert change(h,"confirmed-source-noop",ex,h_version)["order_amount_version"]==h_version
    # Controlled legacy ORIGINAL with money still unpaid: its database attribution is
    # intact, but older same-object audit snapshots omitted the registered field. Reading/
    # keeping the current former employee is not the same as making a new assignment.
    def omit_old_actor_field():
        sql(f"""UPDATE audit_log
               SET old_state=JSON_REMOVE(old_state,'$.order_performance_staff_id'),
                   new_state=JSON_REMOVE(new_state,'$.order_performance_staff_id')
               WHERE store_id={STORE} AND object_type='consumption_order' AND object_id='{int(h)}'
                 AND action_key IN ('product.confirm','order.change_attribution')""")
    omit_old_actor_field()
    assert change(h,"legacy-same-target",ex,h_version,override=True)["order_amount_version"]==h_version
    change(h,"legacy-move-out",cur)
    omit_old_actor_field()  # simulate an old correction with no field in either snapshot
    v_legacy=prop(h)
    change(h,"legacy-cannot-restore",ex,v_legacy,failure=CONFLICT)
    assert prop(h)==v_legacy and t.staff_order(h)["order_performance_staff_id"]==cur
    assert problem(report(staff_id=remote_staff,failure=MISSING))==problem(report(staff_id=ABSENT,failure=MISSING))
    change(oid,"employee-has-no-history-exception",ex,actor=current,failure=CONFLICT)
    version_before=prop(oid)
    restored=change(oid,"owner-historical",ex,override=True)
    assert restored["order_performance_staff_id"]==ex and restored["order_amount_version"]==str(int(version_before)+1)
    assert sql(f"SELECT COUNT(*) FROM active_staff_membership WHERE staff_id={int(ex)}")=="0"
    t.get("getOwnPerformance","/staff/performance/me",actor=former,failure=(401,"SESSION_REVOKED"))
    removed=t.write("removeStaff",member_path+"/remove","e1-remove",{"row_version":disabled["row_version"]})
    assert removed["staff_status"]=="removed"
    assert t.staff_order(oid)["order_performance_staff_id"]==ex
    change(oid,"move-historical-away",cur)
    change(oid,"restore-removed",ex)
    assert report(staff_id=ex)==ZERO
    # The prior receiver and cashier are different on this other order. Ordinary actors,
    # identifiers appearing in notes, an untrusted action, a nested field, and plausible
    # snapshots from another store/order/type are all insufficient to credit a former member.
    field="order_performance_staff_id"
    def seed_decoy(store,object_type,oid_,action,actor_type,old,new):
        # Controlled synthetic audit-only fixture; never write money nor add genuine assignment evidence.
        def literal(x):
            return "NULL" if x is None else "'"+json.dumps(x).replace("'","''")+"'"
        sql(f"""INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,
                     audit_reason,related_request_id,audit_created_at) VALUES({int(store)},'{actor_type}',{int(ex)},
                    '{action}','{object_type}','{int(oid_)}',{literal(old)},{literal(new)},'test note {int(ex)}',
                    'e1-decoy',UTC_TIMESTAMP(3))""")
    change(unrelated,"cashier-alone",ex,failure=CONFLICT)
    for store,otype,obj,action,actor_type,data in [
        (STORE,"refund_record",unrelated,"order.change_attribution","owner",{field:ex}),
        (remote,"consumption_order",unrelated,"order.change_attribution","owner",{field:ex}),
        (STORE,"consumption_order",ABSENT,"order.change_attribution","owner",{field:ex}),
        (STORE,"consumption_order",unrelated,"idempotency.noop_receipt","staff",{field:ex}),
        (STORE,"consumption_order",unrelated,"settlement.payment","staff",{field:ex}),
        (STORE,"consumption_order",unrelated,"product.confirm","customer",{field:ex}),
        (STORE,"consumption_order",unrelated,"order.change_attribution","staff",{"note":ex,"nested":{field:ex}}),
        (STORE,"consumption_order",unrelated,"order.change_attribution","staff",{field:[ex]})]:
        seed_decoy(store,otype,obj,action,actor_type,None,data)
    unrevised=non_effects(unrelated)
    change(unrelated,"untrusted-history",ex,override=True,failure=CONFLICT)
    assert non_effects(unrelated)==unrevised and t.staff_order(unrelated)["order_performance_staff_id"]==cur
    assert report(staff_id=cur)["consumption_paid"]=="10.00"
    # A truly missing past assignment is triaged independently; E1 never assigns it to
    # the owner when reading, changes history automatically, or manufactures audit evidence.
    sql(f"UPDATE consumption_order SET order_performance_staff_id=NULL WHERE order_id={int(unrelated)} AND store_id={STORE}")
    before=non_effects(unrelated)
    assert unrelated not in ids(list_()) and unrelated not in ids(list_(current))
    assert report(staff_id=STORE)["consumption_paid"]=="0.00"
    assert report(staff_id=cur)["consumption_paid"]=="0.00"
    assert report()["consumption_paid"]=="10.00"  # source fact remains in store totals
    change(unrelated,"no-auto-backfill",cur,failure=CONFLICT)
    assert non_effects(unrelated)==before and t.staff_order(unrelated)["order_performance_staff_id"] is None
    # Run the shipped read-only inventory against the two distinct null classes, not just
    # its text. Current pending product requests must not enter the legacy review count.
    waiting=order_id(t.product_request("e1-inventory-valid-null",sku))
    assert t.staff_order(waiting)["order_performance_staff_id"] is None
    grouped={tuple(row.split("\t")) for row in sql((Path(__file__).resolve().parents[1] /
                  "scripts/inspect_performance_nulls.sql").read_text(encoding="utf-8")).splitlines()}
    assert grouped=={(STORE,"legacy_candidate_needs_manual_review","1"),
                     (STORE,"unconfirmed_or_terminated_product","1")},grouped
    assert non_effects(unrelated)==before and t.staff_order(waiting)["order_performance_staff_id"] is None
    print("PASS actual read-only inventory: historic missing attribution and lawful unconfirmed product isolated; no mutation.",flush=True)
    print("PASS E1 scopes, order chronology/phone/cursors, inactive-owner evidence, opaque 404, "
          "both transports, NOOP/receipt immutability, waived and pending originals, no auto-repair.",flush=True)


if __name__=="__main__":
    for name, case in (("sources, periods and real dual Vue",financial),("correction, history and scoped search",attribution_and_lists)):
        print("Running E1:",name,flush=True)
        main(case,client_probe=None,server_env=LOCAL)
    print("PASS isolated E1 only. No E2, C2, production activation or full-stage signoff.")
