"""C1 shape/closed-gate checks against frozen HTTP contracts and a disposable real MySQL."""
import hashlib, re, subprocess, time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from verify_k2 import main
from verify_m3_1_b import Shop, line, order_id, problem

S="910001"

@contextmanager
def occupied(sql, order, settlement, actor, completed_key=None):
    """Hold real row locks in the harness's own MySQL. A blocked DB write cannot pass by rolling back."""
    import os
    native=getattr(sql,"native",None)
    if native is not None:
        from pathlib import Path
        assert Path(sql("SELECT @@datadir",admin=True)).resolve()==(native.dir/"isolated-mysql")
        assert native.processes[0].poll() is None
        lock_command=[str(native.client),"--no-defaults","--protocol=TCP","-h127.0.0.1","-P"+str(native.mysql_port),
                      "-unewpet_dev","-N","-B","--unbuffered","newpet_dev"]
        lock_env={**os.environ,"MYSQL_PWD":native.password}
    else:
        ident=sql("SELECT @@hostname")
        assert re.fullmatch(r"[a-f0-9]{12,64}",ident)
        info=subprocess.run(["docker","inspect","-f",
            '{{index .Config.Labels "com.docker.compose.project"}}:{{index .Config.Labels "com.docker.compose.service"}}',ident],
            check=True,capture_output=True,text=True,timeout=15).stdout.strip()
        assert re.fullmatch(r"newpet-k2-[a-f0-9]{12}:mysql",info),info
        lock_command=["docker","exec","-i",ident,"sh","-c",
             'export MYSQL_PWD="$MYSQL_PASSWORD"; exec mysql -h127.0.0.1 -unewpet_dev -N -B --unbuffered newpet_dev']
        lock_env=None
    token=hashlib.sha256(actor["token"].encode()).hexdigest()
    sql("UPDATE auth_miniapp_session SET idle_expires_at=LEAST(hard_expires_at,UTC_TIMESTAMP(3)+INTERVAL 50 MINUTE) "
        f"WHERE token_digest=UNHEX('{token}')")
    statements=f"""START TRANSACTION;
SELECT order_id FROM consumption_order WHERE store_id={S} AND order_id={int(order)} FOR UPDATE;
SELECT settlement_id FROM order_settlement WHERE store_id={S} AND settlement_id={int(settlement)} FOR UPDATE;
SELECT 1 FROM auth_miniapp_session WHERE token_digest=UNHEX('{token}') FOR SHARE;
SELECT wallet_account_id FROM wallet_account WHERE store_id={S} AND customer_id={S} FOR UPDATE;
"""
    if completed_key is not None:
        assert re.fullmatch(r"[a-z0-9-]+",completed_key)
        statements+=f"""SELECT idempotency_record_id FROM idempotency_record
WHERE scope_kind='store' AND scope_id={S} AND action_key='payment.initial.{int(settlement)}'
 AND idempotency_key='{completed_key}' FOR UPDATE;
"""
    expected=5 if completed_key is not None else 4
    with subprocess.Popen(lock_command,env=lock_env,
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as proc:
        proc.stdin.write(statements+"SELECT CONNECTION_ID();\nSELECT SLEEP(12);\nROLLBACK;\n")
        proc.stdin.close()
        ready=[proc.stdout.readline().strip() for _ in range(expected+1)]
        if not all(x.isdigit() for x in ready):
            raise AssertionError("could not hold the disposable rows: "+repr(ready))
        started=time.monotonic()
        try:
            yield
            assert time.monotonic()-started<9.5,"HTTP waited for blocked order/idempotency/session write lock"
        finally:
            try:sql(f"KILL CONNECTION {int(ready[-1])}",admin=True)
            finally:proc.wait(timeout=15)

def verify(base,sql,start):
    t=Shop(base,sql)
    other_store,founder=t.other()
    staff,_=t.staff()
    sku=t.create_sku("c1-lock-proof",12)["sku_id"]
    def order(tag):
        return t.write("createCounterProductOrder","/staff/product-orders","c1-"+tag,
            {"customer_id":S,"items":[line(sku,1)],"final_receivable_amount":"10.00"},want=201)
    def pay(x,key,payload,actor=None,path=None,failure=None):
        return t.write("recordInitialPayment",(path or t.settlement(x))+"/payments","c1-"+key,payload,actor=actor,want=201,failure=failure)
    def wallet(x):
        return {"order_amount_version":x["order_amount_version"],"final_receivable_amount":"10.00",
                "payment_splits":[{"payment_method":"wallet","payment_amount":"10.00"}]}
    at=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat(timespec="seconds")
    t.write("recordRecharge","/staff/customers/"+S+"/recharges","c1-funded",{
        "row_version":None,"recharge_paid_amount":"30.00","payment_method":"cash","occurred_at":at},want=201)
    a,b=order("primary"),order("other-settlement")
    oid,sid=order_id(a),a["settlements"][0]["settlement_id"]
    w=wallet(a)
    def effects():
        return sql("""SELECT
 (SELECT COUNT(*) FROM idempotency_record WHERE action_key LIKE 'payment.initial.%'),
 (SELECT COUNT(*) FROM audit_log WHERE action_key='payment.initial'),
 (SELECT COUNT(*) FROM outbox_event WHERE event_type='payment.initial'),
 (SELECT COUNT(*) FROM payment_record),(SELECT COUNT(*) FROM payment_split),
 (SELECT COUNT(*) FROM wallet_ledger WHERE event_kind='consumption'),
 (SELECT COUNT(*) FROM inventory_movement),
 (SELECT COALESCE(SUM(principal_balance),0) FROM wallet_account),
 (SELECT COALESCE(SUM(reserved_inventory_qty),0) FROM product_sku)""")
    common=effects()
    t0=(503,"DEPENDENCY_UNAVAILABLE")
    bad=(400,"INVALID_REQUEST")
    no=(404,"NOT_FOUND")
    absent=f"/staff/orders/9999999/settlements/{sid}"
    wrong_parent=t.settlement(a,b["settlements"][0]["settlement_id"])
    assert problem(pay(a,"missing",w,path=absent,actor=founder,failure=no))==problem(pay(a,"foreign",w,actor=founder,failure=no))
    pay(a,"wrong-parent",w,path=wrong_parent,failure=no)
    pay(a,"customer",w,actor=t.customer,failure=(403,"APP_AUDIENCE_MISMATCH"))
    pay(a,"same-store-staff",w,actor=staff,failure=t0)
    ext=dict(w,payment_splits=[{"payment_method":"cash","payment_amount":"10.00","external_collection_id":"910001"}],payment_occurred_at=at)
    pay(a,"unavailable-collection",ext,failure=t0)
    blocked=time.monotonic()
    with occupied(sql,oid,sid,t.owner):
        pay(a,"default-wallet",w,failure=t0)
        pay(a,"before-lock-validation",dict(w,order_amount_version="999",payment_splits=None),failure=bad)
    assert effects()==common
    # Explicit null is legal for only the nullable fields, not for timestamps. Ordinary cash
    # still works with the C write gate off; a valid historical receipt still replays.
    c=order("plain-external")
    cash=dict(wallet(c),coupon_lock_token=None,payment_splits=[{"payment_method":"cash","payment_amount":"10.00",
              "external_collection_id":None}],payment_occurred_at=at)
    received=pay(c,"ordinary-cash",cash)
    assert pay(c,"ordinary-cash",cash)==received and t.funds(order_id(c))==(1,1)
    for tag,payload in [
        ("missing-at",{k:v for k,v in cash.items() if k!="payment_occurred_at"}),
        ("time-null",dict(cash,payment_occurred_at=None)),
        ("malformed-at",dict(cash,payment_occurred_at="2026-01-01T10:00Z")),
        ("null-version",dict(cash,order_amount_version=None)),
        ("duplicate",dict(cash,payment_splits=[cash["payment_splits"][0],cash["payment_splits"][0]])),
        ("bad-token",dict(cash,coupon_lock_token="space token")),
        ("wrong-money",dict(cash,payment_splits=[{"payment_method":"cash","payment_amount":10}]))]:
        # Prior successful key exists; pure bad shape must win over IDEMPOTENCY_CONFLICT.
        pay(c,"ordinary-cash",payload,failure=bad)
    pay(c,"ordinary-cash",dict(cash,final_receivable_amount="9.99"),failure=(409,"IDEMPOTENCY_CONFLICT"))
    assert pay(c,"ordinary-cash",cash)==received
    start(overrides={"NEWPET_COUPONFOUNDATION_ENABLED":"true","NEWPET_COUPONFOUNDATION_SETTLEMENTPOSTING":"true"})
    t=Shop(base,sql)
    r=pay(a,"wallet-paid",w);assert pay(a,"wallet-paid",w)==r and t.funds(oid)==(1,1)
    pay(a,"wallet-paid",dict(w,payment_occurred_at=None),failure=bad)
    start(overrides={"NEWPET_COUPONFOUNDATION_ENABLED":"false","NEWPET_COUPONFOUNDATION_SETTLEMENTPOSTING":"false"})
    t=Shop(base,sql)
    before=effects()
    with occupied(sql,oid,sid,t.owner,"m31b-c1-wallet-paid"):
        assert pay(a,"wallet-paid",w)==r
        pay(a,"wallet-paid",dict(w,final_receivable_amount="9.99"),failure=(409,"IDEMPOTENCY_CONFLICT"))
        pay(a,"wallet-different-after-closed",w,failure=t0)
    assert effects()==before
    assert sql(f"SELECT COUNT(*) FROM wallet_ledger WHERE store_id={S} AND event_kind='consumption'")=="1"
    print("C1 input gate PASS: shape before replay/state; closed 503 / scoped 404 and staff authorization; X-lock blockers prove read-only rejection+replay; ordinary cash and exactly-once wallet preserved.")

if __name__=="__main__":
    main(verify,None,server_control=True,server_env={"NEWPET_COUPONFOUNDATION_ENABLED":"false",
        "NEWPET_COUPONFOUNDATION_SETTLEMENTPOSTING":"false","NEWPET_WALLET_LOCAL_RECHARGE_ENABLED":"true"})
