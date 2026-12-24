"""B + approved replacement C + D: real local CRUD/financial facts, no providers or production."""
from datetime import datetime, timedelta, timezone
from time import monotonic, sleep

from verify_k2 import main
from verify_m3_1_b import Shop, line, order_id, choice, race, INVALID, CONFLICT, VERSION, MISSING, STORE

ROOT="/staff/customers/"+STORE
WALLET=ROOT+"/wallet"
DEP=(503,"DEPENDENCY_UNAVAILABLE")
LIMIT=(422,"REFUND_LIMIT_EXCEEDED")
USED=(409,"RECHARGE_REFUND_OWNER_MANUAL_REQUIRED")
OWNER=(403,"OWNER_REQUIRED_FOR_RECHARGE_REFUND")
MODE=(422,"RECHARGE_REFUND_MODE_INELIGIBLE")

LOCAL={
    "NEWPET_COUPONFOUNDATION_ENABLED":"true",
    "NEWPET_COUPONFOUNDATION_SETTLEMENTPOSTING":"true",
    "NEWPET_WALLET_LOCAL_RECHARGE_ENABLED":"true",
    "NEWPET_WALLET_LOCAL_REFUNDS_ENABLED":"true",
    "NEWPET_WALLET_LOCAL_REFUND_READS_ENABLED":"true",
    "NEWPET_COUPONFOUNDATION_SWEEPINITIALDELAY":"1h",
}

def at(offset=0):
    return (datetime.now(timezone.utc)+timedelta(seconds=offset)).isoformat(timespec="milliseconds")


def exercise(base,sql,restart):
    shop=Shop(base,sql)
    staff,_=shop.staff()
    _,foreign=shop.other()
    sku=shop.create_sku("d-paid-source",30)["sku_id"]
    template=shop.write("createCouponTemplate","/owner/coupon-templates","d-recharge-gift-tpl",{
        "coupon_name":"D original test gift","terms":{"coupon_type":"direct_discount","discount_amount":"1.00",
            "validity_days":7,"applicable_scope":{"business_types":["product"],"sku_ids":[sku]}}},want=201)["coupon_template_id"]
    def wallet(reader=shop):
        return reader.get("getStaffWallet",WALLET)
    def recharge(tag,principal,bonus,gift=False):
        body={"row_version":wallet()["row_version"],"recharge_paid_amount":principal,
              "recharge_bonus_amount":bonus,"wallet_note":"D real local source","payment_method":"cash","occurred_at":at(-86400)}
        if gift: body["recharge_bonus_coupon_items"]=[{"coupon_template_id":template,"coupon_grant_quantity":1}]
        return shop.write("recordRecharge",ROOT+"/recharges","d-source-"+tag,body,want=201)["recharge_id"]
    def coupon(r):
        return sql(f"SELECT coupon_instance_id FROM coupon_instance WHERE source_recharge_id={int(r)}")
    def order(tag,qty):
        return shop.write("createCounterProductOrder","/staff/product-orders","d-order-"+tag,{
            "customer_id":STORE,"items":[line(sku,qty)],"final_receivable_amount":f"{10*qty}.00"},want=201)
    def latest(o):
        return shop.staff_order(order_id(o))
    def lock(o,tag,c):
        return shop.write("lockSettlementCoupon",shop.settlement(o)+"/coupon-lock","d-lock-"+tag,
                          {"order_amount_version":o["order_amount_version"],"coupon_instance_id":c},method="PUT")
    def snapshot(c):
        return sql(f"""SELECT i.removed_at,i.row_version,i.valid_until,l.order_id,l.settlement_id,HEX(l.lock_token),l.lock_expires_at
              FROM coupon_instance i LEFT JOIN coupon_settlement_lock l USING(store_id,coupon_instance_id)
              WHERE i.coupon_instance_id={int(c)}""")
    def pay(o,tag,tenders,token=None,**kw):
        body={"order_amount_version":o["order_amount_version"],"final_receivable_amount":o["settlements"][0]["final_receivable_amount"],
            "payment_splits":[{"payment_method":m,"payment_amount":n} for m,n in tenders],"payment_occurred_at":at(-2)}
        if token:body["coupon_lock_token"]=token
        return shop.write("recordInitialPayment",shop.settlement(o)+"/payments","d-pay-"+tag,body,want=201,**kw)
    def funds():
        return sql("""SELECT (SELECT COUNT(*) FROM refund_record),(SELECT COUNT(*) FROM refund_allocation),
        (SELECT COUNT(*) FROM wallet_recharge_refund),(SELECT COUNT(*) FROM wallet_ledger),
        (SELECT COUNT(*) FROM wallet_bonus_allocation),
        (SELECT COUNT(*) FROM coupon_redemption),(SELECT COUNT(*) FROM inventory_movement),
        (SELECT COUNT(*) FROM outbox_event WHERE event_type IN ('refund.consumption_confirmed','wallet.recharge_refunded')),
        principal_balance,bonus_balance,row_version FROM wallet_account WHERE customer_id=910001""")
    def draft(o,key,*allocations,**kw):
        o=latest(o)
        endpoint=shop.settlement(o)+"/refund-requests"
        result=shop.write("createRefundRequest",endpoint,"d-draft-"+key,
          {"order_amount_version":o["order_amount_version"],"refund_allocations":[
               {"refund_method":m,"refund_method_amount":n} for m,n in allocations]},want=201,**kw)
        return endpoint,result,o["order_amount_version"]
    def confirm_args(path,d,version):
        return path+"/"+d["refund_request_id"]+"/confirm",{"order_amount_version":version,
            "refund_request_version":d["refund_request_version"],"refund_reason":"Original tender recorded after return",
            "refunded_at":at()}
    def confirm(path,key,body,**kw):
        return shop.write("confirmConsumptionRefund",path,"d-confirm-"+key,body,want=201,**kw)
    def top_args(r,principal,mode="standard"):
        return ROOT+"/recharges/"+r+"/refunds",{
            "row_version":wallet()["row_version"],"returned_principal":principal,"refund_mode":mode,
            "wallet_change_reason":"Offline original top-up reimbursement","occurred_at":at()}
    def top(path,key,body,**kw):
        return shop.write("recordRechargeRefund",path,"d-top-"+key,body,want=201,**kw)
    def sources(rid):
        return sql(f"""SELECT a.recharge_id,a.delta_amount FROM wallet_bonus_allocation a
            JOIN wallet_ledger l USING(store_id,wallet_account_id,balance_ledger_id)
            WHERE l.event_kind='consumption_refund' AND l.fact_id={int(rid)} ORDER BY a.recharge_id""")

    # PAY-07: recharge postings create actual source edges rather than direct fixture edits.
    src_a=recharge("a","20.00","12.00",True)
    src_b=recharge("b","20.00","8.00")
    mixed=order("mixed",10)
    original_payment=pay(mixed,"mixed",(("wallet","60.00"),("wechat","40.00")))
    payment_id=original_payment["payment_record_id"]
    assert (wallet()["principal_balance"],wallet()["bonus_balance"])==("0.00","0.00")
    draft_path,d,version=draft(mixed,"early",("wallet","20.00"),("wechat","10.00"))
    path,body=confirm_args(draft_path,d,version)
    baseline=funds(); stock=shop.stock(sku)
    for label,overrides,failure in [
        ("order",{"order_amount_version":"999"},VERSION),("draft",{"refund_request_version":"999"},VERSION),
        ("reason",{"refund_reason":"   "},INVALID),("time",{"refunded_at":None},INVALID),
        ("future",{"refunded_at":at(3600)},INVALID),("predates-pay",{"refunded_at":at(-86400)},INVALID)]:
        confirm(path,label,{**body,**overrides},failure=failure)
    confirm(path,"foreign",body,actor=foreign,failure=MISSING)
    assert funds()==baseline
    sql("CREATE TRIGGER d_fail_outbox BEFORE INSERT ON outbox_event FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='D rollback fixture'",admin=True)
    try:
        confirm(path,"first",body,actor=staff,failure=(500,"INTERNAL_ERROR"))
    finally:
        sql("DROP TRIGGER d_fail_outbox",admin=True)
    assert funds()==baseline and shop.get("getCurrentRefundRequest",draft_path)==d
    first,replay=race(lambda:confirm(path,"first",body,actor=staff),lambda:confirm(path,"first",body,actor=staff))
    assert replay==first and first["settlement"]["refund_amount"]=="30.00"
    assert first["settlement"]["payment_status"]=="partially_refunded" and sources(first["refund_record_id"])==""
    confirm(path,"first",{**body,"refund_reason":"another reason"},actor=staff,failure=(409,"IDEMPOTENCY_CONFLICT"))
    assert (wallet()["principal_balance"],wallet()["bonus_balance"])==("20.00","0.00")
    assert shop.get("getCurrentRefundRequest",draft_path) is None
    p2,d2,v2=draft(mixed,"second",("wallet","30.00"))
    path2,body2=confirm_args(p2,d2,v2)
    concurrent=race(lambda:choice(lambda:confirm(path2,"second-a",body2),{VERSION}),
                    lambda:choice(lambda:confirm(path2,"second-b",body2,actor=staff),{VERSION}))
    assert sum(ok for ok,_ in concurrent)==1
    second=next(item for ok,item in concurrent if ok)
    assert sources(second["refund_record_id"])==f"{src_a}\t10.00"
    assert (wallet()["principal_balance"],wallet()["bonus_balance"])==("40.00","10.00")
    draft(mixed,"over-wallet",("wallet","10.01"),failure=LIMIT)
    draft(mixed,"over-wechat",("wechat","30.01"),failure=LIMIT)
    p3,d3,v3=draft(mixed,"rest",("wallet","10.00"),("wechat","30.00"))
    path3,body3=confirm_args(p3,d3,v3)
    third=confirm(path3,"rest",body3)
    assert sources(third["refund_record_id"])==f"{src_a}\t2.00\n{src_b}\t8.00"
    assert third["settlement"]["payment_status"]=="refunded" and third["settlement"]["paid_amount"]=="100.00"
    assert shop.customer_order(order_id(mixed))["order"]["refund_amount"]=="100.00"
    assert shop.stock(sku)==stock and shop.funds(order_id(mixed))==(1,2)
    assert first==confirm(path,"first",body,actor=staff)
    assert sql(f"""SELECT COUNT(*) FROM payment_split WHERE payment_record_id={int(payment_id)}
        AND wallet_principal_part=40.00 AND wallet_bonus_part=20.00""")=="1"
    assert sql("SELECT COUNT(*) FROM outbox_event WHERE event_type='refund.consumption_confirmed'")=="3"
    assert sql("SELECT COUNT(*) FROM refund_record WHERE refunded_at<=refund_recorded_at AND refund_recorded_by_staff_id IS NOT NULL")=="3"

    # A consumed gift remains historically used, even when consumption refund restored all of it.
    ap,ab=top_args(src_a,"2.00")
    before=funds()
    top(ap,"used-staff",ab,actor=staff,failure=USED)
    top(ap,"used-owner",ab,failure=USED)
    top(ap,"manual-staff",{**ab,"refund_mode":"owner_manual"},actor=staff,failure=OWNER)
    assert funds()==before and snapshot(coupon(src_a)).split("\t")[:2]==["NULL","1"]
    man=top(ap,"manual-owner",{**ab,"refund_mode":"owner_manual"})
    assert man["wallet"]["principal_balance"]=="38.00" and man["wallet"]["bonus_balance"]=="20.00"
    assert sql(f"SELECT recalled_bonus FROM wallet_recharge_refund WHERE recharge_refund_id={int(man['recharge_refund_id'])}")=="0.00"
    assert top(ap,"manual-owner",{**ab,"refund_mode":"owner_manual"})==man

    # Proportional cumulative (one rounding at fen), coupon not touched before full.
    round_id=recharge("round","100.00","1.00",True)
    gift=coupon(round_id)
    pending=order("pending-lock",1)
    quote=lock(pending,"untouched",gift)
    locked=snapshot(gift)
    assert gift==quote["settlement"]["coupon_instance_id"]
    for i,(returned,expected) in enumerate((("33.33","0.33"),("33.33","0.34"))):
        p,b=top_args(round_id,returned)
        if i==0:
            top(p,"ineligible",{**b,"refund_mode":"owner_manual"},failure=MODE)
            top(p,"foreign-scope",b,actor=foreign,failure=MISSING)
            guest=shop.write("createLocalCustomer","/staff/customers","d-other-customer",{"customer_name":"D foreign wallet","customer_contact_wechat":"fixture"},want=201)["customer_id"]
            top("/staff/customers/"+guest+"/recharges/"+round_id+"/refunds","wrong-customer",b,failure=MISSING)
            top(p,"pre-original",{**b,"occurred_at":at(-172800)},failure=INVALID)
        result=top(p,"round-"+str(i),b,actor=staff)
        assert result==top(p,"round-"+str(i),b,actor=staff)
        assert sql(f"SELECT recalled_bonus FROM wallet_recharge_refund WHERE recharge_refund_id={int(result['recharge_refund_id'])}")==expected
        assert snapshot(gift)==locked
    p,b=top_args(round_id,"33.34")
    before=funds()
    top(p,"last",b,failure=CONFLICT)
    assert funds()==before and snapshot(gift)==locked
    lock_path=shop.settlement(pending)+"/release-coupon-lock"
    shop.write("releaseSettlementCoupon",lock_path,"d-release-quote",{
        "order_amount_version":quote["settlement"]["order_amount_version"],"coupon_lock_token":quote["coupon_lock_token"]})
    # If the last payment's outbox rejects, wallet, coupon, refund, audit and receipt are atomic.
    unblocked=snapshot(gift)
    sql("CREATE TRIGGER d_fail_top BEFORE INSERT ON outbox_event FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='D recharge rollback fixture'",admin=True)
    try:
        top(p,"last",b,failure=(500,"INTERNAL_ERROR"))
    finally:
        sql("DROP TRIGGER d_fail_top",admin=True)
    assert funds()==before and snapshot(gift)==unblocked
    end=top(p,"last",b)
    assert top(p,"last",b)==end
    assert sql(f"SELECT returned_principal,recalled_bonus FROM wallet_recharge_refund WHERE recharge_id={int(round_id)} ORDER BY recharge_refund_id")=="33.33\t0.33\n33.33\t0.34\n33.34\t0.33"
    assert snapshot(gift).split("\t")[0]!="NULL"
    ap,ab=top_args(round_id,"0.01")
    top(ap,"over-original",ab,failure=LIMIT)

    # Coupon used only (no bonus balance) also switches the original top-up to owner-manual.
    coupon_only=recharge("used-coupon","10.00","0.00",True)
    cused=coupon(coupon_only)
    sale=order("gift-used",1)
    token=lock(sale,"used-before-refund",cused)["coupon_lock_token"]
    pay(latest(sale),"redeem",(("cash","9.00"),),token=token)
    p,b=top_args(coupon_only,"10.00")
    top(p,"coupon-used",b,failure=USED)
    manual=top(p,"coupon-manual",{**b,"refund_mode":"owner_manual"})
    assert sql(f"SELECT COUNT(*) FROM coupon_redemption WHERE coupon_instance_id={int(cused)}")=="1"

    # No D cross-order changes, not even when the lock's DB expiry is EXACTLY now.
    expiry_id=recharge("expired-lock","10.00","0.00",True)
    expiring=coupon(expiry_id)
    o=order("expired-quote",1)
    q=lock(o,"expired-quote",expiring)
    boundary=sql("SELECT UNIX_TIMESTAMP(UTC_TIMESTAMP(3))")
    sql(f"""UPDATE coupon_settlement_lock SET locked_at=FROM_UNIXTIME({boundary})-INTERVAL 2 MINUTE,
           lock_expires_at=FROM_UNIXTIME({boundary}) WHERE coupon_instance_id={int(expiring)}""")
    pp,bb=top_args(expiry_id,"10.00")
    # Refund occurred before the frozen DB clock even though building the request takes time.
    bb["occurred_at"]=datetime.fromtimestamp(float(boundary)-1, timezone.utc).isoformat(timespec="milliseconds")
    restart(clock=boundary)
    shop.owner=shop.login("staff","owner")  # local mock epoch changes across JVMs
    sid=int(o["settlements"][0]["settlement_id"])
    def other_quote():
        return sql(f"""SELECT s.final_receivable_amount,s.settlement_status,co.order_amount_version
            FROM order_settlement s JOIN consumption_order co USING(store_id,order_id)
            WHERE s.settlement_id={sid}""")
    summary_path=ROOT+"/recharges/"+expiry_id+"/refund-summary"
    def summary():
        return shop.get("getStaffRechargeRefundSummary",summary_path)
    blocked=(snapshot(expiring),other_quote(),funds())
    assert other_quote().split("\t")[0]=="9.00" and summary()["final_refund_blocked_by_coupon_lock"] is True
    top(pp,"expired-lock",bb,failure=CONFLICT)
    assert blocked==(snapshot(expiring),other_quote(),funds())
    # A physical expired row must be cleared by C1, not by D or a forged user token.
    restart(clock=boundary, overrides={"NEWPET_COUPONFOUNDATION_SWEEPINITIALDELAY":"1s",
                                       "NEWPET_COUPONFOUNDATION_SWEEPDELAY":"300ms"})
    shop.owner=shop.login("staff","owner")
    until=monotonic()+15
    while snapshot(expiring).split("\t")[3:] != ["NULL"]*4 and monotonic()<until:
        sleep(0.15)
    restored=other_quote().split("\t")
    assert restored[0]=="10.00" and int(restored[-1])==int(blocked[1].split("\t")[-1])+1,(restored,blocked[1],snapshot(expiring))
    assert summary()["final_refund_blocked_by_coupon_lock"] is False
    assert snapshot(expiring).split("\t")[3:] == ["NULL"]*4
    restart()
    shop.owner=shop.login("staff","owner")
    expired_receipt=top(pp,"expired-lock",bb)
    assert snapshot(expiring).split("\t")[0]!="NULL"
    assert sql("""SELECT (SELECT bonus_balance FROM wallet_account WHERE store_id=910001 AND customer_id=910001)
            =COALESCE((SELECT SUM(delta_amount) FROM wallet_bonus_allocation),0)""")=="1"
    assert sql("SELECT COUNT(*) FROM outbox_event WHERE event_type='wallet.recharge_refunded'")=="6"
    assert all("audit_reason" not in x for x in (end,man,manual))

    # Racing cash settlement against a full recharge refund on a real quote never silently
    # breaks the quote: an effective lock blocks D, or C records prior usage first.
    contested=recharge("race-coupon","10.00","0.00",True)
    cg=coupon(contested)
    co=order("race-coupon",1)
    rt=lock(co,"race-coupon",cg)["coupon_lock_token"]
    co=latest(co)
    rp,rb=top_args(contested,"10.00")
    r1,r2=race(lambda:choice(lambda:top(rp,"race-coupon",rb),{CONFLICT,USED}),
               lambda:pay(co,"race-coupon",(("cash","9.00"),),token=rt))
    assert not r1[0] and r2["settlement"]["coupon_instance_id"]==cg
    assert sql(f"SELECT COUNT(*) FROM wallet_recharge_refund WHERE recharge_id={int(contested)}")=="0"

    # Another charge spends the wallet's principal. Original refundable principal alone
    # cannot permit a refund that overdraws the wallet.
    poor=recharge("principal-cap","10.00","0.00")
    balance=wallet()["principal_balance"]
    due=10*(int(balance.split(".")[0])//10+1)
    from decimal import Decimal
    overflow=order("principal-cap",due//10)
    pay(overflow,"principal-cap",(("wallet",balance),("cash",f"{Decimal(due)-Decimal(balance):.2f}")))
    assert wallet()["principal_balance"]=="0.00"
    lp,lb=top_args(poor,"0.01")
    top(lp,"balance-limit",lb,failure=LIMIT)

    # Gate: all six proposed operations are default closed, with previous local facts retained.
    restart(overrides={"NEWPET_WALLET_LOCAL_REFUNDS_ENABLED":"false","NEWPET_WALLET_LOCAL_REFUND_READS_ENABLED":"false"})
    shut=Shop(base,sql)
    from hashlib import sha256
    h=sha256(shut.owner["token"].encode()).hexdigest()
    scope="token_digest=UNHEX('"+h+"')"
    sql("UPDATE auth_miniapp_session SET idle_expires_at=UTC_TIMESTAMP(3)+INTERVAL 30 MINUTE WHERE "+scope)
    def expiration():
        return sql("SELECT idle_expires_at FROM auth_miniapp_session WHERE "+scope)
    deadline=expiration()
    assert deadline
    before=funds()
    assert shut.write("confirmConsumptionRefund",path3,"d-confirm-rest",body3,want=201)==third
    assert shut.write("recordRechargeRefund",pp,"d-top-expired-lock",bb,want=201)==expired_receipt
    shut.write("confirmConsumptionRefund",path3,"d-confirm-rest",{**body3,"refund_reason":"changed"},failure=(409,"IDEMPOTENCY_CONFLICT"))
    shut.get("getCurrentRefundRequest",draft_path,failure=DEP)
    shut.get("getStaffSettlementRefundSummary",draft_path.removesuffix("/refund-requests")+"/refund-summary",failure=DEP)
    shut.get("getStaffRechargeRefundSummary",summary_path,failure=DEP)
    for op,route,method,data in [
        ("createRefundRequest",draft_path,"POST",{"order_amount_version":v3,"refund_allocations":[{"refund_method":"cash","refund_method_amount":"1.00"}]}),
        ("editRefundRequest",path3.removesuffix("/confirm"),"PUT",{"order_amount_version":v3,"refund_request_version":"1","refund_allocations":[{"refund_method":"cash","refund_method_amount":"1.00"}]}),
        ("closeRefundRequest",path3.removesuffix("/confirm")+"/close","POST",{"order_amount_version":v3,"refund_request_version":"1"})]:
        shut.write(op,route,"disabled-"+op,data,method=method,failure=DEP)
    shut.write("confirmConsumptionRefund",path3,"disabled",body3,want=201,failure=DEP)
    shut.write("recordRechargeRefund",pp,"disabled-recharge",bb,want=201,failure=DEP)
    assert expiration()==deadline and funds()==before
    print("PASS M3.2-D local posting: original wallet/wechat allocations, exact retries and rollback, "
          "source-gift restitution, historied-use owner manual, approved proportional cents, partial locked gift unchanged, "
          "full-release/expiry, wallet invariants, real ledger/readback, no inventory change, default-off gate.",flush=True)


if __name__=="__main__":
    main(exercise,client_probe=None,server_control=True,server_env=LOCAL)
