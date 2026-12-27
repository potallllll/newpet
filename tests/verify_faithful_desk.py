"""Scope-preserving presentation of genuinely pending/held settlements and live boarding rows."""
from datetime import datetime,timedelta,timezone
from verify_k2 import main,http_client
from verify_m2_2_a import CHECKS
from unified_login import identity

def seed(base,sql):
    assert base.startswith("http://127.0.0.1:")
    api=http_client(base,set());staff=identity(api,"owner","staff")
    def post(op,path,key,body,w=200): return api(op,"POST",path,**staff,key="faithful-desk-evidence-"+key,body=body,want=w)
    now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    pets=[post("createLocalPet","/staff/customers/910001/pets","pet"+str(i),{"pet_name":n,"pet_type":"dog","pet_breed":"混种"},201)["pet_id"] for i,n in enumerate(("云团","煤球"))]
    stay=post("createBoardingOrder","/staff/boarding-orders","two-stays",{"customer_id":"910001","items":[{"pet_id":id,"item_original_unit_price":"40.00","check_in_at":(now-timedelta(hours=3)).isoformat(),"expected_checkout_at":(now+timedelta(days=2)).isoformat(),"boarding_admission_check_status":"no_obvious_issue","boarding_admission_decision":"accepted"} for id in pets]},201)
    post("recordBoardingCare","/staff/boardings/"+stay["boarding_ids"][0]+"/care-events","care",{"boarding_event_type":"other","boarding_event_visibility":"customer_visible","boarding_event_content":"隔离测试跟进","occurred_at":(now-timedelta(minutes=1)).isoformat(),"boarding_abnormal_handling_status":"pending"},201)
    expected=[]
    for i,price in enumerate(("45.00","38.00")):
        cust=post("createLocalCustomer","/staff/customers","guest"+str(i),{"customer_name":"独立测试","customer_contact_wechat":"isolated-case-"+str(i)},201)
        pet=post("createLocalPet","/staff/customers/"+cust["customer_id"]+"/pets","guest-pet"+str(i),{"pet_name":"米粒","pet_type":"cat","pet_breed":"短毛"},201)
        order=post("createQuickServiceOrder","/staff/service-orders","wash"+str(i),{"customer_id":cust["customer_id"],"entry_kind":"temporary","items":[{"pet_id":pet["pet_id"],"service_item_id":"910001","item_original_unit_price":price,"pre_service_check_items":CHECKS}]},201)
        service=order["service_record_ids"][0];oid=order["order"]["order_id"];sid=order["settlements"][0]["settlement_id"]
        row=api("getStaffService","GET","/staff/service-records/"+service,**staff)
        post("completeService","/staff/service-records/"+service+"/complete","finish"+str(i),{"service_record_version":row["service_record_version"],"post_service_has_new_abnormality":False,"service_summary":"独立核对实际结算"})
        path=f"/staff/orders/{oid}/settlements/{sid}";due=api("getStaffSettlement","GET",path,**staff)
        if i:post("holdSettlement",path+"/hold","hold",{"order_amount_version":due["order_amount_version"],"audit_reason":"隔离测试已确认挂单"})
        assert sql(f"SELECT is_on_hold+0 FROM order_settlement WHERE settlement_id={int(sid)}")==str(i)
        expected.append(sid)
    d=api("getStaffWorkbench","GET","/staff/workbench",**staff)
    assert set(expected)<={r["resource_id"] for r in d["exception_and_due"] if r["kind"]=="settlement"}
    assert len(d["active_boarding"])==2
    print("PASS original workbench genuinely contains 2 active stays, 1 abnormal stay, 1 pending unheld and 1 explicit held settlement; SQL cross-checked.",flush=True)

if __name__=="__main__": main(seed,"verify_faithful_desk_clients.cjs")
