"""TECH-05: LocalCustomerInput optional vs nullable; shared non-blank and gift checks."""
from verify_k2 import main
from verify_m3_1_b import Shop, INVALID
from verify_m3_2_d_posting import at, LOCAL, ROOT, WALLET

def nonblank(base,sql):
    if not __debug__ or not base.startswith("http://127.0.0.1:") or not base.endswith("/api/v1"):
        raise RuntimeError("fresh local synthetic fixture required")
    assert sql("SELECT COUNT(*) FROM wallet_ledger")=="0"
    s=Shop(base,sql)
    blank="\u00a0\ufeff\u2007\u202f"
    def snapshot():
        return sql("""SELECT (SELECT COUNT(*) FROM store_customer),(SELECT COUNT(*) FROM owner_pet),
             (SELECT COUNT(*) FROM service_item),(SELECT COUNT(*) FROM wallet_ledger),
             (SELECT COUNT(*) FROM wallet_recharge),(SELECT COUNT(*) FROM audit_log),
             (SELECT COUNT(*) FROM idempotency_record)""")
    before=snapshot()
    def reject(label,op,path,req,want=INVALID,actor=None):
        s.write(op,path,"blank-"+label,req,want=201,actor=actor,failure=want)

    mobile="19999005973"
    path="/staff/customers"
    for label,req in [
        ("phone-null",{"customer_contact_mobile":None,"customer_contact_wechat":"synthetic-A"}),
        ("wechat-null",{"customer_contact_wechat":None,"customer_contact_mobile":mobile}),
        ("phone-space",{"customer_contact_mobile":"\u00a0"}),
        ("wechat-space",{"customer_contact_wechat":"\ufeff"}),
        ("customer-name",{"customer_name":blank,"customer_contact_wechat":"synthetic-B"})]:
        reject(label,"createLocalCustomer",path,{"customer_name":"合成顾客",**req})
    reject("pet","createOwnedPet","/customer/pets",
           {"pet_name":"\u202f","pet_type":"cat"},actor=s.customer)
    reject("service","createServiceItem","/owner/service-items",
           {"business_item_category":"other","service_item_name":"\u2007","reference_price":"15.00"})
    def funds(**req):
        return {"row_version":s.get("getStaffWallet",WALLET)["row_version"],"recharge_paid_amount":"10.00",
                "payment_method":"cash","occurred_at":at(-125),"wallet_note":blank,**req}
    reject("gift","recordRecharge",ROOT+"/recharges",funds(recharge_bonus_amount="5.00"),want=(422,"REQUIRED_GIFT_NOTE"))
    reject("no-gift","recordRecharge",ROOT+"/recharges",funds())
    assert snapshot()==before
    named=s.write("createLocalCustomer",path,"blank-phone-null",{
        "customer_name":"合成顾客","customer_contact_wechat":"synthetic-A"},want=201)
    assert named["customer_contact_mobile"] is None and named["customer_contact_wechat"]=="synthetic-A"

    note=funds(recharge_bonus_amount="5.00",wallet_note="合成赠金确认")
    def send():return s.write("recordRecharge",ROOT+"/recharges","blank-gift",note,want=201)
    assert send()==send()
    account=s.get("getStaffWallet",WALLET)
    assert (account["principal_balance"],account["bonus_balance"])==("10.00","5.00")
    print("PASS TECH-05 9 invalid writes produce no fact or idempotency record; omitted contact valid, gift replay once")

if __name__=="__main__":main(nonblank,None,server_env=LOCAL)
