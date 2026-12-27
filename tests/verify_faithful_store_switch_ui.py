"""03g §11: real personal store preference, true alternate-store target and persisted store deactivation."""
import os,subprocess,tempfile,time
from pathlib import Path
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE
from verify_m2_2_a import CHECKS

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql)
    entering=t.login('customer','founder');other=t.write('registerOwnerStore','/owner/store','r37-store',{'store_name':'河畔宠物工作室','store_address':'合成河畔街 2 号'},actor=entering,want=201)['store_id'];founder=t.login('staff','founder')
    name=t.get('getPublicStore','/stores/'+other,actor=t.public)['store_name']
    settings=t.get('getBusinessSettings','/owner/business-settings',actor=founder)
    t.write('replaceBusinessSettings','/owner/business-settings','r37-hours',{**settings,'store_business_hours':[{'weekday':i,'local_start':'08:00','local_end':'20:00'} for i in range(1,8)],'store_temporary_closures':[]},actor=founder,method='PUT')
    item=t.write('createServiceItem','/owner/service-items','r37-live-item',{'business_item_category':'wash','service_item_name':'河畔专属洗护','reference_price':'33.00'},actor=founder,want=201)
    dt=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=4)).replace(hour=10,minute=0,second=0,microsecond=0)
    ap=t.write('createAppointment','/customer/stores/'+other+'/appointments','r37-other-ap',{'appointment_type':'wash','requested_start_at':dt.isoformat(),'items':[{'pet_id':STORE,'service_item_id':item['service_item_id']}]},actor=t.customer,want=201)
    aid=ap['appointment_id'];st=t.write('confirmAppointment','/staff/appointments/'+aid+'/confirm','r37-confirm',{'appointment_version':ap['appointment_version']},actor=founder)
    second=t.write('convertAppointment','/staff/appointments/'+aid+'/convert','r37-arrive',{'appointment_version':st['appointment_version']},actor=founder,want=201)
    sid,=second['service_record_ids'];second_id=second['order']['order_id']
    t.write('disableServiceItem','/owner/service-items/'+item['service_item_id']+'/disable','r37-disable-item',{'service_item_version':item['service_item_version']},actor=founder)
    first=t.write('createQuickServiceOrder','/staff/service-orders','r37-first-true-order',{'customer_id':STORE,'entry_kind':'member','items':[{'pet_id':STORE,'service_item_id':'910001','item_original_unit_price':'80.00','pre_service_check_items':CHECKS}]},want=201)['order']['order_id']
    assert not t.get('listPublicAppointmentServices','/stores/'+other+'/appointment-services',actor=t.public)['items']
    assert t.get('getOwnService','/customer/stores/'+other+'/service-records/'+sid,actor=t.customer)['service_customer_status']=='pending'
    def facts():return [sql('SELECT COUNT(*) FROM '+n) for n in ('store_customer','owner_pet','appointment','consumption_order','service_record','payment_record')]
    original=facts();assert original[-4:]==['1','2','2','0']
    with tempfile.TemporaryDirectory(prefix='newpet-store-transition-') as tmp:
        path=Path(tmp)
        def run(phase):
            env={**os.environ,'UI_DESIGN_SCENARIO':'store-change','UI_APT_PHASE':phase,'UI_OTHER_STORE':other,'UI_OTHER_NAME':name,'UI_STORE_A_ORDER':first,'UI_STORE_B_ORDER':second_id,'UI_STORE_B_SERVICE':sid,'UI_STORE_SYNC':tmp}
            proc=subprocess.Popen(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env=env)
            try:
                if phase=='retire':
                    expiry=time.monotonic()+80
                    while not (path/'selected').exists() and proc.poll() is None and time.monotonic()<expiry:time.sleep(.075)
                    if not (path/'selected').exists():raise AssertionError('browser never explicitly selected B before deactivation')
                    assert (path/'selected').read_text()==other
                    # Only the owned fixture: emulate a store already deactivated by its existing administrative process.
                    sql("UPDATE store SET store_status='deactivated',store_staff_session_generation=store_staff_session_generation+1 WHERE store_id="+other)
                    assert all(s['store_id']!=other for s in t.get('listPublicStores','/stores',actor=t.public)['items'])
                    (path/'inactive').write_text(other)
                assert proc.wait(timeout=150)==0
            finally:
                if proc.poll() is None:proc.terminate();proc.wait(timeout=8)
        run('change');assert facts()==original;run('retire');assert facts()==original
    assert sql('SELECT COUNT(*) FROM consumption_order WHERE order_id IN ('+first+','+second_id+')')=='2'
    print('PASS real two-store choices, typed books and different actual originals; closing booking items retained the original B service. Actual deactivation of last-selected B and its explicit link require a new choice. Re-selection of A never replays the B target, migrates customers, creates bookings, or changes money.')
if __name__=='__main__':main(scenario,client_probe=None)
