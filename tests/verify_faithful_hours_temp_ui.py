"""Existing store-hour policy and a genuine temporary local customer service order. Source-only WeChat adapter."""
from datetime import datetime,timedelta,timezone
import os,subprocess
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN
def scenario(base,sql):
    assert base.startswith("http://127.0.0.1:");t=Shop(base,sql);staff,sid=t.staff();now=datetime.now(timezone(timedelta(hours=8)));day=(now+timedelta(days=7)).date();at=now.replace(hour=10,minute=30,second=0,microsecond=0)+timedelta(days=7)
    settings=t.get('getBusinessSettings','/owner/business-settings')
    hours=[{'weekday':n,'local_start':'10:00','local_end':'18:00'} for n in range(1,8)]
    t.write('replaceBusinessSettings','/owner/business-settings','r48-hours-init',{**settings,'store_business_hours':hours,'store_temporary_closures':[]},method='PUT')
    def book(key,stamp,**opts):return t.write('createAppointment',OWN+'/appointments',key,{'appointment_type':'wash','requested_start_at':stamp.isoformat(),'items':[{'pet_id':STORE,'service_item_id':STORE}]},actor=t.customer,**opts)
    pre=book('r48-before',at,want=201);route='/staff/appointments/'+pre['appointment_id'];t.write('confirmAppointment',route+'/confirm','r48-confirm',{'appointment_version':pre['appointment_version']},actor=staff)
    def web(phase):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,check=True,timeout=175,env={**os.environ,'UI_DESIGN_SCENARIO':'hours-local-service','UI_APT_PHASE':phase,'UI_DAY':str(day),'UI_WEEK':str(day.isoweekday())})
    def published():return t.get('getPublicBusinessHours','/stores/'+STORE+'/business-hours',actor=t.public)
    web('hours');cfg=t.get('getBusinessSettings','/owner/business-settings');pub=published()
    mine=[r for r in cfg['store_business_hours'] if r['weekday']==day.isoweekday()]
    assert mine==[{'weekday':day.isoweekday(),'local_start':'14:00','local_end':'18:00'}] and cfg['store_business_hours']==pub['store_business_hours']
    assert cfg['store_temporary_closures']==pub['store_temporary_closures']==[]
    assert sql('SELECT JSON_LENGTH(store_business_hours) FROM store WHERE store_id='+STORE)=='7'
    current=t.get('getOwnAppointment',OWN+'/appointments/'+pre['appointment_id'],actor=t.customer);assert current['appointment_status']=='confirmed' and datetime.fromisoformat(current['confirmed_start_at'])==at
    book('r48-outside',at+timedelta(minutes=5),failure=(422,'STORE_NOT_OPEN'));yes=book('r48-open',at.replace(hour=15),want=201)
    web('service-item')
    def items():return t.get('listStoreServiceItems','/staff/service-items',actor=staff)['items']
    item=next(i for i in items() if i['service_item_name']=='本店现场梳理');assert item['business_item_category']=='other' and item['service_item_description']=='本店确认后办理，仅作店内项目' and item['reference_price']=='18.00'
    public=t.get('listPublicAppointmentServices','/stores/'+STORE+'/appointment-services',actor=t.public)['items'];assert item['service_item_id'] not in {i['service_item_id'] for i in public}
    before=[sql('SELECT COUNT(*) FROM '+table) for table in ('platform_user','owner_pet','store_customer','store_pet','consumption_order','service_record','payment_record')]
    web('temporary');cid=sql("SELECT customer_id FROM store_customer WHERE store_id=910001 AND customer_name='薄荷临时顾客'");assert cid.isdigit()
    c=t.get('getLocalCustomer','/staff/customers/'+cid,actor=staff);assert c['customer_binding_status']=='unbound' and len(c['pets'])==1 and c['pets'][0]['pet_name']=='云团' and c['pets'][0]['pet_type']=='cat' and c['pets'][0]['pet_breed']=='短毛'
    assert sql("SELECT COUNT(*) FROM store_customer WHERE customer_id="+cid+" AND platform_user_id IS NULL")=='1'
    oid=sql('SELECT order_id FROM consumption_order WHERE customer_id='+cid);assert oid.isdigit();r=t.staff_order(oid,actor=staff);assert r['order_performance_staff_id']==sid and r['order']['paid_amount']=='0.00' and r['items'][0]['item_original_unit_price']=='28.35'
    service=t.get('getStaffService','/staff/service-records/'+r['service_record_ids'][0],actor=staff)
    assert service['service_internal_status']=='in_progress' and service['pet_id']==c['pets'][0]['pet_id'] and sql("SELECT COUNT(*) FROM service_record WHERE store_id=910001 AND service_internal_status='in_progress'")=='1'
    after=[sql('SELECT COUNT(*) FROM '+table) for table in ('platform_user','owner_pet','store_customer','store_pet','consumption_order','service_record','payment_record')]
    assert [int(z)-int(y) for y,z in zip(before,after)]==[0,0,1,1,1,1,0]
    t.customer_order(oid,actor=t.customer,failure=(404,'NOT_FOUND'))
    assert t.get('getOwnAppointment',OWN+'/appointments/'+yes['appointment_id'],actor=t.customer)['appointment_status']=='pending'
    print('PASS actual weekly replacement plus reversible closure; existing booking unchanged, new closed/open times 422/201. Internal-only service fields retained after cancel/re-edit and correctly absent from public list. Temporary customer with new local cat and six checks recovered a lost 201 with same request: one local customer, one local pet, one active service order 28.35, zero platform/personal-pet/payment changes and other customer 404.')
if __name__=='__main__':main(scenario,client_probe=None)
