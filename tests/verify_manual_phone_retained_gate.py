"""One isolated Spring/SQL fixture. Provide compiled candidate and optionally the original R66 native package."""
import os, subprocess
from pathlib import Path
from verify_k2 import ROOT,main

def scenario(base,sql):
    assert base.startswith("http://127.0.0.1:")
    tables=["platform_user","wechat_binding","active_staff_membership","store_customer","wallet_ledger","consumption_order","payment_record"]
    def counts(): return list(map(int,sql("SELECT "+",".join("(SELECT COUNT(*) FROM "+t+")" for t in tables)).split("\t")))
    before=counts()
    run=lambda directory,mode: subprocess.run(["node",str(ROOT/"tests/verify_manual_phone_retained_gate.cjs"),base,str(Path(directory).resolve(strict=True)),mode],cwd=ROOT,check=True,timeout=100)
    if "NEWPET_BASELINE_NATIVE_DIR" in os.environ:
        run(os.environ["NEWPET_BASELINE_NATIVE_DIR"],"baseline")
        assert counts()==before
    run(os.environ.get("NEWPET_CANDIDATE_NATIVE_DIR",ROOT/"apps/miniapp/dist/build/mp-weixin"),"candidate")
    assert [x-y for x,y in zip(counts(),before)]==[1,1,0,0,0,0,0]
    assert sql("SELECT COUNT(*) FROM platform_user u JOIN wechat_binding w ON w.platform_user_id=u.platform_user_id WHERE u.self_reported_mobile='+8619900000004' AND u.verified_mobile IS NULL AND u.mobile_verified_at IS NULL")=="1"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.mobile_entered'")=="1"
    print("PASS isolated SQL: one new customer, one matching WeChat binding, one enrollment audit, still unverified; no membership, offline customer, ledger, order or payment rows.")
if __name__=="__main__":main(scenario,None)
