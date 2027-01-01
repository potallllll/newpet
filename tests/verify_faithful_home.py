"""First-party fixture with actual order/boarding/appointment state; no production connection."""
from datetime import datetime, timezone, timedelta
from verify_k2 import main, http_client
from verify_m2_2_a import CHECKS
from unified_login import identity

def seed(base,sql):
    assert base.startswith("http://127.0.0.1:")
    api=http_client(base,set())
    cu=identity(api,"customer","customer"); staff=identity(api,"owner","staff")
    post=lambda op,path,actor,key,body,want=200: api(op,"POST",path,**actor,key="faithful-home-regression-"+key,body=body,want=want)
    order=post("createQuickServiceOrder","/staff/service-orders",staff,"svc",{"customer_id":"910001","entry_kind":"member",
      "items":[{"pet_id":"910001","service_item_id":"910001","item_original_unit_price":"80.00","pre_service_check_items":CHECKS}]},201)
    service=order["service_record_ids"][0]
    local=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    at=(local+timedelta(days=3)).replace(hour=10,minute=30); ap="/customer/stores/910001/appointments"
    # Three genuine pending appointments plus a wash require a 'more' navigation.
    for i in range(3):
        r=post("createAppointment",ap,cu,"book"+str(i),{"appointment_type":"wash",
            "requested_start_at":(at+timedelta(days=i)).isoformat(),"items":[{"pet_id":"910001","service_item_id":"910001"}]},201)
        assert sql(f"SELECT COUNT(*) FROM appointment WHERE appointment_id={int(r['appointment_id'])} AND appointment_status='pending'")=="1"
    assert api("getOwnService","GET",f"/customer/stores/910001/service-records/{service}",**cu)["service_customer_status"]=="in_progress"
    assert sql(f"SELECT viewed_result_revision FROM service_record WHERE service_record_id={int(service)}")=="0"
    print("PASS real DB setup: three separately persisted pending appointments, one in-progress wash; unopened revision=0.",flush=True)

if __name__=="__main__": main(seed,"verify_faithful_home_clients.cjs")
