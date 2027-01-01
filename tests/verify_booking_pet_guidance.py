"""Disposable local SQL/HTTP/native-event browser regression. No production or user DB."""
import os,subprocess
from pathlib import Path
from verify_k2 import main,http_client

def scenario(base,sql):
    assert base.startswith("http://127.0.0.1:")
    assert sql("SELECT COUNT(*) FROM owner_pet WHERE platform_user_id=910002")=="0"
    assert sql("SELECT COUNT(*) FROM owner_pet WHERE platform_user_id=910001")=="1"
    assert sql("SELECT COUNT(*) FROM appointment")=="0"
    choices=http_client(base,set())("listPublicAppointmentServices","GET","/stores/910001/appointment-services")["items"]
    service=next(i["service_item_id"] for i in choices if i["service_category"]=="wash")
    assert service in {"910001","910002"} and not any(i["service_category"]=="groom" for i in choices)
    env={**os.environ,"UI_DESIGN_SCENARIO":"booking-pets"}
    f=Path(__file__).with_name("verify_miniapp_design_ui.cjs")
    subprocess.run(["node",str(f),base],env=env,check=True,timeout=150)
    assert sql("SELECT COUNT(*) FROM owner_pet WHERE platform_user_id=910002 AND pet_name='预约引导样宠'")=="1"
    assert sql("SELECT COUNT(*) FROM owner_pet WHERE platform_user_id=910001")=="1"
    assert sql("SELECT COUNT(*) FROM appointment")=="1"
    readback=sql("""SELECT CONCAT_WS('|',p.platform_user_id,c.platform_user_id,p.pet_name,a.store_id,a.appointment_status,
CAST(i.service_item_id AS CHAR),DATE_FORMAT(a.requested_start_at,'%H:%i:%s'),r.revision_kind,r.revision_status)
FROM appointment a JOIN store_customer c ON c.customer_id=a.customer_id AND c.store_id=a.store_id
JOIN appointment_revision r ON r.appointment_id=a.appointment_id AND r.store_id=a.store_id AND r.customer_id=a.customer_id
JOIN appointment_revision_item i ON i.appointment_revision_id=r.appointment_revision_id AND i.store_id=a.store_id AND i.customer_id=a.customer_id
JOIN store_pet s ON s.store_pet_id=i.store_pet_id AND s.store_id=i.store_id AND s.customer_id=i.customer_id
JOIN owner_pet p ON p.owner_pet_id=s.owner_pet_id AND p.platform_user_id=s.owner_platform_user_id""")
    assert readback=="910002|910002|预约引导样宠|910001|pending|"+service+"|02:30:00|initial|pending",readback
    print("PASS SQL: one owner-scoped pet, original ordinary customer's pet retained, one pending appointment with same store/customer/pet/service and UTC 02:30 = Beijing 10:30; closed-time request did not persist.",flush=True)
def no_store(base,sql):
    sql("UPDATE store SET store_status='deactivated',store_staff_session_generation=store_staff_session_generation+1 WHERE store_id=910001")
    assert sql("SELECT COUNT(*) FROM store WHERE store_status='active'")=="0"
    env={**os.environ,"UI_DESIGN_SCENARIO":"booking-no-store"}
    subprocess.run(["node",str(Path(__file__).with_name("verify_miniapp_design_ui.cjs")),base],env=env,check=True,timeout=60)
    assert sql("SELECT COUNT(*) FROM appointment")=="0"
    print("PASS SQL no-active-store fixture: zero appointment rows.",flush=True)
if __name__=="__main__":
    main(scenario,None)
    main(no_store,None)
