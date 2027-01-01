"""Two real projections: customer wallet + informative notice; employee appointment notice resolves to the original."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from verify_k2 import main,http_client,ROOT
from unified_login import identity
from verify_m3_1_b import eventually
def scenario(base,sql,start):
    assert base.startswith("http://127.0.0.1:");api=http_client(base,set())
    customer=identity(api,"customer","customer");owner=identity(api,"owner","staff")
    now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    sw=api("getStaffWallet","GET","/staff/customers/910001/wallet",**owner)
    cu0=api("getOwnWallet","GET","/customer/stores/910001/wallet",**customer)
    # Use only the repository's existing disposable-local recording fixture for setup.
    # Confirm the default gate first; restore it before testing either displayed experience.
    body={"row_version":sw["row_version"],"recharge_paid_amount":"76.50","recharge_bonus_amount":"5.00","wallet_note":"隔离登记赠送说明","payment_method":"cash","occurred_at":(now-timedelta(minutes=2)).isoformat()}
    rejected=api("recordRecharge","POST","/staff/customers/910001/recharges",**owner,key="ui-wallet-default-closed",want=503,error="DEPENDENCY_UNAVAILABLE",body=body)
    assert sql("SELECT COUNT(*) FROM wallet_recharge")=="0"
    start(overrides={"NEWPET_WALLET_LOCAL_RECHARGE_ENABLED":"true"})
    owner=identity(api,"owner","staff")
    rc=api("recordRecharge","POST","/staff/customers/910001/recharges",**owner,key="ui-wallet-receipt",want=201,
      body=body)
    start()
    customer=identity(api,"customer","customer");owner=identity(api,"owner","staff")
    ap=api("createAppointment","POST","/customer/stores/910001/appointments",**customer,key="ui-wallet-book",want=201,
      body={"appointment_type":"wash","requested_start_at":(now+timedelta(days=2)).replace(hour=10,minute=30,second=0).isoformat(),"items":[{"pet_id":"910001","service_item_id":"910001"}]})
    def target(who,pred):
        return eventually(lambda:next((m for m in api("listOwnMessages","GET","/messages?store_id=910001",**who)["items"] if pred(m)),None),bool,"real notice projection",timeout=25)
    msg=target(customer,lambda m:m["message_title"]=="充值完成" and m["jump_target"] is None)
    emp=target(owner,lambda m:m["message_type"]=="staff.appointment.create" and m["jump_target"]["appointment_id"]==ap["appointment_id"])
    w=api("getOwnWallet","GET","/customer/stores/910001/wallet",**customer)
    assert Decimal(w["available_balance"])-Decimal(cu0["available_balance"])==Decimal("81.50")
    def fact():return sql("SELECT CONCAT_WS('|',principal_balance,bonus_balance,row_version) FROM wallet_account WHERE customer_id=910001 AND store_id=910001")
    v=fact()
    for role,m in (("customer",msg),("staff",emp)):
        mid=str(int(m["message_id"]))
        assert sql("SELECT read_at IS NULL FROM in_app_message WHERE message_id="+mid)=="1"
        env={**os.environ,"UI_DESIGN_SCENARIO":"wallet-inbox-real","UI_INBOX_ROLE":role,"UI_INBOX_ID":mid,"UI_WALLET_AMOUNT":w["available_balance"],"UI_WALLET_PRINCIPAL":w["principal_balance"],"UI_WALLET_BONUS":w["bonus_balance"],"UI_APPOINTMENT":ap["appointment_id"]}
        subprocess.run(["node",str(ROOT/"tests/verify_miniapp_design_ui.cjs"),base],cwd=ROOT,env=env,check=True,timeout=140)
        assert sql("SELECT read_at IS NOT NULL FROM in_app_message WHERE message_id="+mid)=="1"
        assert fact()==v
    assert api("getOwnWallet","GET","/customer/stores/910001/wallet",**customer)==w
    assert sql("SELECT COUNT(*) FROM wallet_recharge WHERE recharge_id="+rc["recharge_id"]+" AND recharge_paid_amount=76.50 AND recharge_bonus_amount=5.00")=="1"
    print("PASS both genuine isolated mailbox reads wrote only their own read_at. Principal/bonus balance/version and the original offline recharge remained unchanged.")
if __name__=="__main__":main(scenario,client_probe=None,server_control=True)
