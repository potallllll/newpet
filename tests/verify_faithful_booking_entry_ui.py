"""CU07/CU08/CU14: separate WeChat identity from phone, then independently test one two-pet booking."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main,http_client
from unified_login import identity

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');api=http_client(base,set());cu=identity(api,'customer','customer');st=identity(api,'owner','staff')
    slot=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=3)).replace(hour=10,minute=30,second=0,microsecond=0)
    cat=api('createOwnedPet','POST','/customer/pets',**cu,key='r35-second-owner-pet',body={'pet_name':'小芝麻','pet_type':'cat','pet_breed':'短毛'},want=201)['pet_id']
    options=api('listPublicAppointmentServices','GET','/stores/910001/appointment-services')['items'];wash=[r for r in options if r['service_category']=='wash'];assert len(wash)==2
    def domain():return [int(sql('SELECT COUNT(*) FROM '+table)) for table in ('platform_user','wechat_binding','store_customer','active_staff_membership','owner_pet','appointment','consumption_order','payment_record')]
    before=domain()
    def web(phase):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'booking-identity','UI_APT_PHASE':phase,'UI_BOOK_CAT':cat,'UI_BOOK_SLOT':slot.date().isoformat()},timeout=155,check=True)
    web('unbound');assert domain()==before
    assert int(sql('SELECT COUNT(*) FROM auth_wechat_session WHERE revoked_at IS NOT NULL'))>=1
    web('bind');assert domain()==[before[0]+1,before[1]+1,*before[2:]]
    after_bind=domain();web('form')
    after=domain();assert after[:5]==after_bind[:5] and after[5:]==[1,0,0]
    aid=sql('SELECT CAST(appointment_id AS CHAR) FROM appointment');assert aid.isdigit()
    expected={('910001',wash[0]['service_item_id']),(cat,wash[1]['service_item_id'])}
    for route,operation,actor in [(f'/customer/stores/910001/appointments/{aid}','getOwnAppointment',cu),('/staff/appointments/'+aid,'getStaffAppointment',st)]:
        ap=api(operation,'GET',route,**actor);assert ap['appointment_status']=='pending' and datetime.fromisoformat(ap['requested_start_at'])==slot and ap['confirmed_start_at'] is None and ap['special_request']=='两只宠物请分别核对项目'
        # Customer uses personal IDs, employee uses store-pet IDs; map the latter explicitly.
        actual={(i['pet_id'] if actor is cu else sql('SELECT CAST(owner_pet_id AS CHAR) FROM store_pet WHERE store_id=910001 AND store_pet_id='+i['pet_id']),i['service_item_id']) for i in ap['items']}
        assert actual==expected,(operation,actual,expected)
    assert sql('SELECT COUNT(*) FROM appointment_revision WHERE appointment_id='+aid+" AND revision_kind='initial' AND revision_status='pending'")=='1'
    assert sql('SELECT COUNT(*) FROM appointment_revision_item i JOIN appointment_revision r USING(appointment_revision_id,store_id,customer_id) WHERE r.appointment_id='+aid)=='2'
    assert sql("SELECT DATE_FORMAT(requested_start_at,'%H:%i') FROM appointment WHERE appointment_id="+aid)=='02:30'
    print('PASS independent WeChat-only login and refusal created no user, phone, store link or appointment; approved local phone proof added one binding without new customer or employee. Closed slot really rejected, valid double tap persisted one two-pet initial booking, exact separate item IDs and note, Beijing 10:30, and no service or payment.')
if __name__=='__main__':main(scenario,client_probe=None)
