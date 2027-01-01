"""Real HTML/Vue interactions + local API + SQL; provider callbacks are synthetic, not a WeChat device."""
import os,subprocess
from verify_k2 import ROOT, main
def scenario(base,sql):
    assert base.startswith("http://127.0.0.1:")
    counts="SELECT "+",".join("(SELECT COUNT(*) FROM "+t+")" for t in ["store","active_staff_membership","owner_pet","appointment","consumption_order","payment_record","store_customer"])
    before=sql(counts)
    subprocess.run(["node",str(ROOT/"tests/verify_miniapp_design_ui.cjs"),base],check=True,cwd=ROOT,timeout=180,env={**os.environ,"UI_DESIGN_SCENARIO":"manual-phone","UI_POINTER_INPUT":"1"})
    assert sql(counts)==before
    assert sql("SELECT COUNT(*) FROM platform_user WHERE verified_mobile='+8619900000004' AND self_reported_mobile IS NULL AND mobile_verified_at IS NOT NULL")=="1"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key IN ('auth.mobile_entered','auth.mobile_verified')")=="2"
    print("PASS UI confirmed by independent persisted SQL: one verified upgraded account, one creation/one verification audit, zero store/order/asset writes.")
if __name__=="__main__":main(scenario,None)
