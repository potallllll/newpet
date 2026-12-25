"""A real disposable Redis loss must not renew, steal or spend an ordinary coupon lock."""
import json, re, subprocess
from verify_k2 import main
from verify_m3_1_b import Shop, line, order_id
def scenario(base,sql):
    s=Shop(base,sql)
    sku=s.create_sku("cache",2)["sku_id"]
    x=s.write("createCounterProductOrder","/staff/product-orders","cache-order",
              {"customer_id":"910001","items":[line(sku,1)],"final_receivable_amount":"10.00"},want=201)
    terms={"coupon_type":"direct_discount","discount_amount":"2.00","validity_days":1,"applicable_scope":{"business_types":["product"]}}
    sql(f"""INSERT INTO coupon_template(coupon_template_id,store_id,coupon_name,terms_json) VALUES(770001,910001,'fixture',JSON_OBJECT());
 INSERT INTO coupon_instance(coupon_instance_id,store_id,customer_id,coupon_template_id,coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until)
 VALUES(770001,910001,910001,770001,'manual_grant','coupon','{json.dumps({"coupon_name":"fixture","terms":terms})}',
 UTC_TIMESTAMP(3)-INTERVAL 1 DAY,UTC_TIMESTAMP(3)+INTERVAL 1 DAY)""")
    args={"order_amount_version":x["order_amount_version"],"coupon_instance_id":"770001"}
    path=s.settlement(x)
    receipt=s.write("lockSettlementCoupon",path+"/coupon-lock","cache-lock",args,method="PUT")
    def state():
        return sql("SELECT CONCAT_WS(',',HEX(lock_token),locked_at,lock_expires_at) FROM coupon_settlement_lock WHERE coupon_instance_id=770001")
    before=state();assert before
    def docker(*argv):
        return subprocess.run(["docker",*argv],check=True,capture_output=True,text=True,timeout=20).stdout.strip()
    # Nail the boundary to THIS harness's random project and one specific running service.
    # Never act on the host cache, a name supplied by a request, or another checkout's container.
    native=getattr(sql,"native",None)
    if native is not None:
        import os
        from pathlib import Path
        assert Path(sql("SELECT @@datadir",admin=True)).resolve()==(native.dir/"isolated-mysql")
        def owned_redis(*args):
            assert native.processes[1].poll() is None
            cmd=[str(native.redis.with_name("redis-cli"+native.ext)),"-h","127.0.0.1","-p",str(native.redis_port),*args]
            return subprocess.check_output(cmd,env={**os.environ,"REDISCLI_AUTH":native.redis_secret},text=True,timeout=20).strip()
        assert owned_redis("PING")=="PONG"
        flush=lambda:owned_redis("FLUSHDB")
        pause=lambda:owned_redis("CLIENT","PAUSE","15000","ALL")
        resume=lambda:owned_redis("CLIENT","UNPAUSE")
    else:
        mysql=sql("SELECT @@hostname")
        assert re.fullmatch("[a-f0-9]{12,64}",mysql)
        assert docker("inspect","-f",'{{index .Config.Labels "com.docker.compose.service"}}',mysql)=="mysql"
        project=docker("inspect","-f",'{{index .Config.Labels "com.docker.compose.project"}}',mysql)
        assert re.fullmatch(r"newpet-k2-[a-f0-9]{12}",project)
        redis=docker("ps","--no-trunc","-q","--filter","label=com.docker.compose.project="+project,
                     "--filter","label=com.docker.compose.service=redis")
        assert re.fullmatch("[a-f0-9]{64}",redis)
        flush=lambda:docker("exec",redis,"redis-cli","FLUSHDB")
        pause=lambda:docker("pause",redis)
        resume=lambda:docker("unpause",redis)
    assert flush()=="OK" and state()==before
    assert s.write("lockSettlementCoupon",path+"/coupon-lock","cache-lock",args,method="PUT")==receipt
    pause()
    try:
        assert s.write("lockSettlementCoupon",path+"/coupon-lock","cache-lock",args,method="PUT")==receipt
        assert state()==before
        assert sql("SELECT COUNT(*) FROM coupon_redemption")=="0" and s.funds(order_id(x))==(0,0)
    finally:resume()
    assert s.write("releaseSettlementCoupon",path+"/release-coupon-lock","cache-release",{
        "order_amount_version":receipt["settlement"]["order_amount_version"],"coupon_lock_token":receipt["coupon_lock_token"]})["final_receivable_amount"]=="10.00"
    print("PASS: isolated Redis FLUSHDB and unreachable cache, identical database lock/token/deadline, no financial changes.")
if __name__=="__main__":main(scenario,None,server_env={"NEWPET_COUPONFOUNDATION_ENABLED":"true"})
