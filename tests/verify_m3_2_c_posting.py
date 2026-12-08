"""C settlement posting only: genuine local HTTP/DB, explicitly refuses to count supplements/fixture issuance."""
import json, os, subprocess
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path
from verify_k2 import main
from verify_m3_1_b import Shop, line, order_id, race, choice
S="910001"
def test(base,sql):
    shop=Shop(base,sql)
    then=lambda days:(datetime.now(timezone.utc)-timedelta(days=days)).isoformat(timespec="seconds")
    now=then(1)
    def recharge(tag,principal,bonus,ago,gift=None):
        view=shop.get("getStaffWallet","/staff/customers/"+S+"/wallet")
        return shop.write("recordRecharge","/staff/customers/"+S+"/recharges",tag,{
            "row_version":view["row_version"],"recharge_paid_amount":principal,"recharge_bonus_amount":bonus,
            "wallet_note":"local settlement test","occurred_at":then(ago),"payment_method":"cash",
            **({"recharge_bonus_coupon_items":[{"coupon_template_id":gift,"coupon_grant_quantity":1}]} if gift else {})},want=201)["recharge_id"]
    sku=shop.create_sku("settle-original",45)["sku_id"]
    gift_template=None
    if os.environ.get("NEWPET_C_WITH_B")=="1":
        gift_template=shop.write("createCouponTemplate","/owner/coupon-templates","posting-real-gift-template",
                {"coupon_name":"recharge gift","terms":{"coupon_type":"direct_discount","discount_amount":"5.00",
                 "validity_days":7,"applicable_scope":{"business_types":["product"],"sku_ids":[sku]}}},want=201)["coupon_template_id"]
    r1=recharge("posting-source-first","10.00","12.00",1,gift_template)
    r2=recharge("posting-source-backfill","10.00","50.00",3)
    first,second=sql(f"SELECT recharge_id FROM wallet_recharge ORDER BY created_at,recharge_id").splitlines()
    assert (first,second)==(r1,r2) and sql("SELECT recharge_id FROM wallet_recharge ORDER BY occurred_at,recharge_id LIMIT 1")==r2
    def order(tag,qty,sku=sku):
        return shop.write("createCounterProductOrder","/staff/product-orders","posting-"+tag,{
            "customer_id":S,"items":[line(sku,qty)],"final_receivable_amount":f"{10*qty}.00"},want=201)
    def loc(x):return shop.settlement(x)
    def snap(x):return shop.staff_order(order_id(x))
    seq=750000
    def issue(amount,sku=sku):
        nonlocal seq
        seq+=1
        terms={"coupon_type":"direct_discount","discount_amount":amount,"validity_days":7,
               "applicable_scope":{"business_types":["product"],"sku_ids":[sku]}}
        if os.environ.get("NEWPET_C_WITH_B")=="1":
            tpl=shop.write("createCouponTemplate","/owner/coupon-templates",str(seq)+"tpl",
                           {"coupon_name":"independently issued","terms":terms},want=201)
            grant=shop.write("grantCustomerCoupons","/staff/customers/"+S+"/coupons/grants",str(seq)+"grant",
                             {"items":[{"coupon_template_id":tpl["coupon_template_id"],"coupon_grant_quantity":1}]},want=201)
            return grant["coupon_instance_ids"][0]
        sql(f"""INSERT INTO coupon_template(coupon_template_id,store_id,coupon_name,terms_json) VALUES({seq},{S},'fixture',JSON_OBJECT());
 INSERT INTO coupon_instance(coupon_instance_id,store_id,customer_id,coupon_template_id,coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until)
 VALUES({seq},{S},{S},{seq},'manual_grant','coupon','{json.dumps({"coupon_name":"issued fixture","terms":terms})}',
 UTC_TIMESTAMP(3)-INTERVAL 1 DAY,UTC_TIMESTAMP(3)+INTERVAL 1 DAY)""")
        return str(seq)
    def lock(x,key,c):
        return shop.write("lockSettlementCoupon",loc(x)+"/coupon-lock",key,{"order_amount_version":x["order_amount_version"],
                          "coupon_instance_id":c},method="PUT")
    def pay(x,key,body,**kw):
        return shop.write("recordInitialPayment",loc(x)+"/payments",key,body,want=201,**kw)
    def split(method,amount):return {"payment_method":method,"payment_amount":amount}
    def payload(x,entries,token=None,at=None):
        d={"order_amount_version":x["order_amount_version"],"final_receivable_amount":x["settlements"][0]["final_receivable_amount"],
           "payment_splits":entries}
        if token is not None:d["coupon_lock_token"]=token
        if at is not None:d["payment_occurred_at"]=at
        return d
    def balances():return sql("SELECT CONCAT_WS(',',principal_balance,bonus_balance) FROM wallet_account WHERE store_id=910001 AND customer_id=910001")
    def alloc():return sql("SELECT CONCAT_WS(',',recharge_id,SUM(delta_amount)) FROM wallet_bonus_allocation GROUP BY recharge_id ORDER BY recharge_id")
    x=order("mixed",7)
    c=sql(f"SELECT coupon_instance_id FROM coupon_instance WHERE store_id={S} AND source_recharge_id={int(r1)} AND coupon_source_type='recharge_gift'") if gift_template else issue("5.00")
    assert c and c.isdigit()
    token=lock(x,"lock-mixed",c)["coupon_lock_token"];x=snap(x)
    mixed=payload(x,[split("wallet","50.00"),split("cash","15.00")],token,now)
    assert x["settlements"][0]["final_receivable_amount"]=="65.00" and balances()=="20.00,62.00"
    for k,body,e in [("amount",dict(mixed,final_receivable_amount="64.99"),(409,"RECEIVABLE_AMOUNT_CONFLICT")),
                     ("sum",dict(mixed,payment_splits=[split("wallet","50.00"),split("cash","14.00")]),(422,"PAYMENT_TOTAL_MISMATCH")),
                     ("no-time",{k:v for k,v in mixed.items() if k!="payment_occurred_at"},(400,"INVALID_REQUEST")),
                     ("bad-token",dict(mixed,coupon_lock_token="other"),(422,"COUPON_UNAVAILABLE"))]:
        pay(x,k,body,failure=e)
        assert balances()=="20.00,62.00" and sql("SELECT COUNT(*) FROM coupon_redemption")=="0" and shop.funds(order_id(x))==(0,0)
    received=pay(x,"charge-mixed",mixed);assert pay(x,"charge-mixed",mixed)==received
    payment=received["payment_record_id"]
    assert balances()=="0.00,32.00" and alloc()==f"{r1},0.00\n{r2},32.00"
    assert sql(f"SELECT CONCAT_WS(',',payment_amount,wallet_principal_part,wallet_bonus_part) FROM payment_split WHERE payment_record_id={int(payment)} AND payment_method='wallet'")=="50.00,20.00,30.00"
    assert sql(f"SELECT COUNT(*) FROM wallet_ledger l JOIN payment_record p ON p.payment_record_id=l.fact_id WHERE l.event_kind='consumption' AND p.payment_record_id={int(payment)} AND l.principal_delta=-20 AND l.bonus_delta=-30 AND l.created_at=p.payment_confirmed_at AND l.occurred_at=p.payment_confirmed_at AND p.payment_occurred_at < l.occurred_at")=="1"
    assert sql(f"SELECT COUNT(*) FROM coupon_redemption WHERE coupon_instance_id={int(c)} AND order_id={int(order_id(x))}")=="1"
    assert received["settlement"]["coupon_instance_id"]==c and received["settlement"]["paid_amount"]=="65.00"
    assert shop.funds(order_id(x))==(1,2) and sql("SELECT COUNT(*) FROM coupon_settlement_lock")=="0"
    # Full discount is not a financial posting: explicit waiver with reason and original token only.
    zero=order("zero",1);zc=issue("10.00");zt=lock(zero,"lock-zero",zc)["coupon_lock_token"];zero=snap(zero)
    shop.waive(zero,"zero-reason",why="   ",fields={"coupon_lock_token":zt},failure=(400,"INVALID_REQUEST"))
    shop.waive(zero,"zero-token",failure=(422,"COUPON_UNAVAILABLE"))
    waived=shop.waive(zero,"zero-post",fields={"coupon_lock_token":zt})
    assert shop.waive(zero,"zero-post",fields={"coupon_lock_token":zt})==waived
    assert waived["settlement_status"]=="waived" and waived["coupon_instance_id"]==zc and shop.funds(order_id(zero))==(0,0)
    assert balances()=="0.00,32.00" and sql("SELECT COUNT(*) FROM coupon_redemption")=="2"
    # Two orders independently try to take the same 32 bonus; no overdraw or half sale.
    a,b=order("fight-a",3),order("fight-b",3)
    def attempt(x,k):return choice(lambda:pay(x,k,payload(x,[split("wallet","30.00")])),{(422,"INSUFFICIENT_BALANCE")})
    answers=race(lambda:attempt(a,"winner-a"),lambda:attempt(b,"winner-b"))
    assert sum(ok for ok,_ in answers)==1 and balances()=="0.00,2.00"
    loss,win=(b,a) if answers[0][0] else (a,b)
    assert shop.funds(order_id(loss))==(0,0) and shop.funds(order_id(win))==(1,1)
    assert alloc()==f"{r1},0.00\n{r2},2.00"
    led=shop.get("listOwnWalletLedger","/customer/stores/"+S+"/wallet/ledger",actor=shop.customer)["items"]
    assert {r["order_id"] for r in led if r["balance_change_type"]=="consumption"}=={order_id(x),order_id(win)}
    # Real backfill after spending may not change previously written allocations.
    prior=sql("SELECT recharge_id,balance_ledger_id,delta_amount FROM wallet_bonus_allocation WHERE delta_amount<0 ORDER BY balance_ledger_id,recharge_id")
    recharge("posting-after-backdated","20.00","5.00",8)
    assert sql("SELECT recharge_id,balance_ledger_id,delta_amount FROM wallet_bonus_allocation WHERE delta_amount<0 ORDER BY balance_ledger_id,recharge_id")==prior
    assert sql("""SELECT COUNT(*) FROM payment_split s LEFT JOIN wallet_ledger l ON l.store_id=s.store_id AND l.wallet_account_id=s.wallet_account_id
 AND l.event_kind='consumption' AND l.fact_id=s.payment_record_id WHERE s.payment_method='wallet' AND
 (l.balance_ledger_id IS NULL OR s.wallet_principal_part<>-l.principal_delta OR s.wallet_bonus_part<>-l.bonus_delta)""")=="0"
    print("C posting PASS: real recharge sources/backfills, principal-first, mixed splits, pure-wallet clock, contention, wallet retry, order readback and 1x redemption / explicit zero waiver.")
    if gift_template:print("B+C PASS: HTTP template -> real recharge_gift linked to original wallet/recharge -> selected at POS -> mixed settlement -> same instance redeemed once.")
    if os.environ.get("NEWPET_C_CLIENT_REGRESSION")=="1":
        recharge("posting-client-cash","50.00","0.00",1)
        def fixture(tag,qty,discount):
            # Reuse known available stock for the last two independent orders. This avoids
            # consuming the actual 60/min author-write budget on redundant SKU setup.
            item=sku if tag in {"wallet","session"} else shop.create_sku("client-"+tag,qty+1)["sku_id"]
            o=order("client-"+tag,qty,item)
            d={"order":order_id(o),"settlement":o["settlements"][0]["settlement_id"]}
            if discount:d["coupon"]=issue(discount,item)
            return d
        fs={"store_id":S,"customer_id":S,"zero":fixture("zero",1,"10.00"),"mixed":fixture("mixed",2,"5.00"),"wallet":fixture("wallet",1,None),"session":fixture("session",1,"2.00")}
        testdir=Path(__file__).resolve().parent
        subprocess.run(["node",str(testdir/"verify_m3_2_c_clients.cjs"),base,json.dumps(fs)],cwd=testdir.parent,check=True,timeout=150)

def scoped_rule_scenarios(shop,sql,at):
    # Three distinct products with the same real HTTP-recorded 10.00 price: category matches
    # all, but the coupon's SKU subset intentionally excludes the third product.
    a,b,out=[shop.create_sku("scoped-"+n,30)["sku_id"] for n in ("a","b","exclude")]
    def order(tag,entries,original=None):
        total=10*sum(qty for _,qty in entries)
        return shop.write("createCounterProductOrder","/staff/product-orders","scope-order-"+tag,{
                "customer_id":S,"items":[line(sku,qty) for sku,qty in entries],
                "final_receivable_amount":original or f"{total}.00"},want=201)
    def coupon(tag,kind,**properties):
        terms={"coupon_type":kind,"validity_days":7,"applicable_scope":{"business_types":["product"],
            "sku_ids":[a,b]},**properties}
        if os.environ.get("NEWPET_C_WITH_B")=="1":
            tpl=shop.write("createCouponTemplate","/owner/coupon-templates","scope-template-"+tag,
                    {"coupon_name":"approved scope "+tag,"terms":terms},want=201)["coupon_template_id"]
            return shop.write("grantCustomerCoupons","/staff/customers/"+S+"/coupons/grants","scope-grant-"+tag,{
                "items":[{"coupon_template_id":tpl,"coupon_grant_quantity":1}]},want=201)["coupon_instance_ids"][0]
        index={"threshold":760001,"half":760002,"round-once":760003,"more-than-eligible":760004,"zero":760005,"drift":760006}[tag]
        snap=json.dumps({"coupon_name":"scoped fixture "+tag,"terms":terms})
        sql(f"""INSERT INTO coupon_template(coupon_template_id,store_id,coupon_name,terms_json) VALUES({index},{S},'fixture',JSON_OBJECT());
INSERT INTO coupon_instance(coupon_instance_id,store_id,customer_id,coupon_template_id,coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until)
VALUES({index},{S},{S},{index},'manual_grant','coupon','{snap}',UTC_TIMESTAMP(3)-INTERVAL 1 DAY,UTC_TIMESTAMP(3)+INTERVAL 1 DAY)""")
        return str(index)
    def choices(x):
        return {row["coupon_instance_id"] for row in shop.get("listSettlementCoupons",shop.settlement(x)+"/available-coupons")["items"]}
    def lock(x,tag,c,**kw):
        return shop.write("lockSettlementCoupon",shop.settlement(x)+"/coupon-lock","scope-lock-"+tag,{
             "order_amount_version":x["order_amount_version"],"coupon_instance_id":c},method="PUT",**kw)
    def pay(x,tag,receipt,**kw):
        current=shop.staff_order(order_id(x));t=receipt["coupon_lock_token"]; amount=receipt["settlement"]["final_receivable_amount"]
        return shop.write("recordInitialPayment",shop.settlement(current)+"/payments","scope-pay-"+tag,{
            "order_amount_version":receipt["settlement"]["order_amount_version"],"final_receivable_amount":amount,
            "payment_splits":[{"payment_method":"cash","payment_amount":amount}],"payment_occurred_at":at,"coupon_lock_token":t},want=201,**kw)
    def snap(c):
        raw=sql("SELECT calculation_snapshot FROM coupon_redemption WHERE coupon_instance_id="+str(int(c)))
        if raw:return json.loads(raw)["coupon_calculation"]
    def amt(receipt,amount,delta):
        s=receipt["settlement"]
        assert s["final_receivable_amount"]==amount and s["manual_adjustment_amount"]==delta,(receipt,amount,delta)
    t=coupon("threshold","full_reduction",minimum_spend="20.00",discount_amount="3.00")
    below=order("below",[(a,1),(out,8)])
    assert t not in choices(below)  # total 90, eligible subtotal only 10
    lock(below,"below",t,failure=(422,"COUPON_UNAVAILABLE"))
    assert shop.funds(order_id(below))==(0,0)
    above=order("threshold",[(a,1),(b,1),(out,1)])
    assert t in choices(above)
    r=lock(above,"threshold",t);amt(r,"27.00","-3.00");assert lock(above,"threshold",t)==r
    p=pay(above,"threshold",r);assert pay(above,"threshold",r)==p and shop.funds(order_id(above))==(1,1)
    assert snap(t)=={"eligible_subtotal":"20.00","exact_discount":"3.00","rounded_discount":"3.00"}
    for tag,entries,total,discount,exact,eligible in [
              ("half",[(a,1),(out,1)],"19.99","-0.01","0.005000","10.00"),
              ("round-once",[(a,1),(b,1),(out,1)],"29.99","-0.01","0.010000","20.00")]:
        c=coupon(tag,"percentage_discount",discount_rate="0.9995")
        x=order(tag,entries)
        assert c in choices(x)
        r=lock(x,tag,c);amt(r,total,discount);assert lock(x,tag,c)==r
        pay(x,tag,r)
        assert snap(c)=={"eligible_subtotal":eligible,"exact_discount":exact,"rounded_discount":"0.01"}
    c=coupon("more-than-eligible","direct_discount",discount_amount="60.00")
    some=order("outside-charge-remains",[(a,1),(out,2)])
    q=lock(some,"remaining",c);amt(q,"20.00","-10.00")
    pay(some,"remaining",q)
    assert snap(c)=={"eligible_subtotal":"10.00","exact_discount":"10.00","rounded_discount":"10.00"}
    # No allocation exists for a manually adjusted pre-coupon total. No guesses in either write or list.
    z=coupon("zero","direct_discount",discount_amount="100.00"); legacy=order("legacy",[(a,1),(out,1)],"19.50")
    assert z not in choices(legacy)
    lock(legacy,"legacy",z,failure=(422,"COUPON_UNAVAILABLE"))
    assert shop.staff_order(order_id(legacy))["settlements"][0]["final_receivable_amount"]=="19.50"
    assert shop.funds(order_id(legacy))==(0,0) and snap(z) is None
    free=order("free",[(a,1)]);r=lock(free,"free",z);amt(r,"0.00","-10.00")
    assert r["settlement"]["settlement_status"]=="pending" and snap(z) is None
    assert shop.funds(order_id(free))==(0,0)
    waived=shop.waive(shop.staff_order(order_id(free)),"scoped-explicit-zero",fields={"coupon_lock_token":r["coupon_lock_token"]})
    assert waived["settlement_status"]=="waived" and shop.funds(order_id(free))==(0,0)
    # Simulate drift from a legacy direct import, moving value across SKU scope without changing total.
    d=coupon("drift","percentage_discount",discount_rate="0.9995")
    affected=order("drift",[(a,1),(out,1)]);r=lock(affected,"drift",d);amt(r,"19.99","-0.01")
    oid=int(order_id(affected))
    # Both exact results still round to 0.01. The changed eligible amount must still invalidate the quote.
    sql(f"UPDATE consumption_order_item SET item_original_amount=IF(sku_id={int(a)},10.01,9.99) WHERE order_id={oid}")
    pay(affected,"drift",r,failure=(422,"COUPON_UNAVAILABLE"))
    assert shop.funds(str(oid))==(0,0) and snap(d) is None
    assert sql(f"SELECT COUNT(*) FROM coupon_settlement_lock WHERE order_id={oid}")=="1"
    sql(f"UPDATE consumption_order_item SET item_original_amount=10.00 WHERE order_id={oid}")
    pay(affected,"drift",r)
    print("C scoped-price PASS: eligible-only threshold and amount, SKU exclusion, capped discount, exact half-fen, sum then one rounding, replay, legitimate waiver, legacy/drift fail closed.")

def scoped(base,sql):
    at=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat(timespec="seconds")
    scoped_rule_scenarios(Shop(base,sql),sql,at)

if __name__=="__main__":
    main(scoped if os.environ.get("NEWPET_C_SCOPED_ONLY")=="1" else test,None,server_env={"NEWPET_COUPONFOUNDATION_ENABLED":"true","NEWPET_COUPONFOUNDATION_SETTLEMENTPOSTING":"true",
                              "NEWPET_WALLET_LOCAL_RECHARGE_ENABLED":"true"})
