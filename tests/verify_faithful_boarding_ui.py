"""R12/R14: verified store pet associations, UI persistence and separate-session corrections."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from verify_k2 import main,ROOT,http_client
from unified_login import identity
def scenario(base,sql):
    assert base.startswith("http://127.0.0.1:")
    api=http_client(base,set());cu=identity(api,"customer","customer");staff=identity(api,"owner","staff")
    def write(op,path,body,actor,key,status=201):
        return api(op,"POST",path,body=body,**actor,key="faithful-boarding-ui-"+key,want=status)
    now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    pets=[write("createOwnedPet","/customer/pets",{"pet_name":name,"pet_type":"dog","pet_breed":"混种"},cu,"pet"+str(i))["pet_id"] for i,name in enumerate(("云团","煤球"))]
    # Legitimate store mirrors are created by an actual customer appointment; do not link IDs by SQL.
    write("createAppointment","/customer/stores/910001/appointments",{"appointment_type":"wash",
        "requested_start_at":(now+timedelta(days=3)).replace(hour=10,minute=30,second=0).isoformat(),
        "items":[{"pet_id":p,"service_item_id":"910001"} for p in pets]},cu,"appointment")
    client=api("getLocalCustomer","GET","/staff/customers/910001",**staff)
    counterparts=[next(p["pet_id"] for p in client["pets"] if p["pet_name"]==name) for name in ("云团","煤球")]
    checkin=(now-timedelta(days=2)).replace(hour=3,minute=0,second=0).isoformat()
    order=write("createBoardingOrder","/staff/boarding-orders",{"customer_id":"910001","items":[
        {"pet_id":p,"item_original_unit_price":"40.00","check_in_at":checkin,"expected_checkout_at":(now+timedelta(days=2)).isoformat(),
         "boarding_belongings":["food","bowl"] if i==0 else [],"boarding_admission_check_status":"no_obvious_issue","boarding_admission_decision":"accepted"} for i,p in enumerate(counterparts)]},staff,"admit")
    ids={api("getStaffBoarding","GET","/staff/boardings/"+sid,**staff)["pet_id"]:sid for sid in order["boarding_ids"]}
    first,second=[ids[p] for p in counterparts]
    event=write("recordBoardingCare","/staff/boardings/"+first+"/care-events",{"boarding_event_type":"other","boarding_event_visibility":"customer_visible",
        "boarding_event_content":"隔离测试跟进","occurred_at":(now-timedelta(minutes=2)).isoformat(),"boarding_abnormal_handling_status":"pending"},staff,"care")
    def own(id):return api("getOwnBoarding","GET","/customer/stores/910001/boardings/"+id,**cu)
    assert own(first)["pet_id"]==pets[0] and own(second)["pet_id"]==pets[1]
    subprocess.run(["node",str(ROOT/"tests/verify_faithful_boarding_build.cjs"),base],cwd=ROOT,check=True,timeout=45)
    def web(mode):
        subprocess.run(["node",str(ROOT/"tests/verify_miniapp_design_ui.cjs"),base],cwd=ROOT,
            env={**os.environ,"UI_DESIGN_SCENARIO":"boarding-journey","UI_BOARDING_PHASE":mode},check=True,timeout=200)
    web("checkout")
    assert sql("SELECT COUNT(*) FROM boarding_care_event WHERE boarding_event_visibility='store_internal' AND boarding_event_content='仅本店的云端验收照护' AND boarding_id="+second)=="1"
    assert "仅本店的云端验收照护" not in str(own(second)["care_timeline"])
    assert sql("SELECT COUNT(*) FROM consumption_order_item i JOIN boarding_stay b ON i.order_item_id=b.order_item_id WHERE b.boarding_id="+second+" AND i.item_original_unit_price=42.50")=="1"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='boarding.rate' AND object_id="+second+" AND audit_reason='已核对本宠整次实际约定日价'")=="1"
    def facts():
        a=api("getStaffBoarding","GET","/staff/boardings/"+first,**staff);b=api("getStaffBoarding","GET","/staff/boardings/"+second,**staff)
        assert a["boarding_status"]=="checked_out" and b["boarding_status"]=="in_store" and b["actual_checkout_at"] is None
        assert (own(first)["boarding_status"],own(second)["boarding_status"])==("pending_settlement","boarding")
        get="/staff/orders/"+a["order_id"]+"/settlements/"+a["settlement_id"]
        fee=api("getStaffSettlement","GET",get,**staff)
        assert fee["boarding_ids"]==[first] and fee["settlement_status"]=="pending" and fee["paid_amount"]=="0.00"
        assert sql("SELECT COUNT(*) FROM payment_record WHERE settlement_id="+a["settlement_id"])=="0"
        assert sql("SELECT GROUP_CONCAT(boarding_id ORDER BY boarding_id) FROM boarding_settlement_item WHERE settlement_id="+a["settlement_id"])==first
        nights=int(sql("SELECT FLOOR((UNIX_TIMESTAMP(actual_checkout_at)+18000)/86400)-FLOOR((UNIX_TIMESTAMP(check_in_at)+18000)/86400) FROM boarding_stay WHERE boarding_id="+first))
        assert int(a["boarding_billable_nights"])==nights and Decimal(fee["final_receivable_amount"])==Decimal(a["item_original_unit_price"])*nights
        return a,fee
    before,fee0=facts();assert before["boarding_checkout_confirmed_at"] and int(before["boarding_billable_nights"])>=1
    print("PASS initial split: one selected pet detached into its own pending batch, sibling stays active; customer/status/SQL agree. Nights/receivable/paid:",before["boarding_billable_nights"],fee0["final_receivable_amount"],fee0["paid_amount"],flush=True)
    web("correction");after,fee1=facts()
    assert before["settlement_id"]==after["settlement_id"] and before["actual_checkout_at"]==after["actual_checkout_at"]
    assert before["boarding_checkout_confirmed_at"]==after["boarding_checkout_confirmed_at"] and int(after["boarding_billable_nights"])==int(before["boarding_billable_nights"])+1
    assert Decimal(fee1["final_receivable_amount"])-Decimal(fee0["final_receivable_amount"])==Decimal(after["item_original_unit_price"])
    print("PASS second authenticated session corrected the same unpaid original batch, +1 night; first confirmation timestamp unchanged, no payment or sibling checkout.",flush=True)
    # Reading a customer's genuine notification is not a staff treatment action.
    eid=event["boarding_event_id"]
    mid=sql("SELECT m.message_id FROM in_app_message m JOIN outbox_event e USING(outbox_event_id) WHERE m.recipient_user_id=910001 AND e.event_type='boarding.care' AND e.subject_id='"+eid+"' LIMIT 1")
    assert mid.isdigit()
    ack=api("readOwnMessage","POST","/messages/"+mid+"/read?store_id=910001",**cu,key="faithful-boarding-ui-ack")
    assert ack["acknowledged"] and sql("SELECT read_at IS NOT NULL FROM in_app_message WHERE message_id="+mid)=="1"
    def get_event():return next(r for r in api("getStaffBoarding","GET","/staff/boardings/"+first,**staff)["care_timeline"] if r["boarding_event_id"]==eid)
    assert get_event()["boarding_abnormal_handling_status"]=="pending" and get_event()["row_version"]==event["row_version"]
    web("resolve");changed=get_event()
    assert changed["boarding_abnormal_handling_status"]=="handled" and changed["boarding_abnormal_handling_result"]=="已核对现场情况并完成处理"
    assert int(changed["row_version"])==int(event["row_version"])+1
    assert sql("SELECT CONCAT_WS('|',COUNT(*),MIN(row_version)) FROM boarding_care_event WHERE boarding_id="+first+" AND boarding_event_id="+eid)=="1|"+changed["row_version"]
    timeline=own(first)["care_timeline"];mine=next(r for r in timeline if r["boarding_event_id"]==eid)
    assert mine["boarding_event_content"]=="隔离测试跟进" and not ({"boarding_abnormal_handling_status","boarding_abnormal_handling_result"}&mine.keys())
    assert "已核对现场情况并完成处理" not in str(timeline)
    assert sql("SELECT COUNT(*) FROM outbox_event WHERE event_type='boarding.care' AND subject_id='"+eid+"'")=="1"
    print("PASS separately read notification leaves original abnormal event pending; empty handling result cannot save. Explicit actual result advances the same event once without new notification and stays private in customer's GET.",flush=True)
if __name__=="__main__": main(scenario,client_probe=None)
