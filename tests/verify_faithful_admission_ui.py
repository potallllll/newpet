"""ST46 genuine two-pet arrival and explicit separate decline. No media provider, payment, or real store."""
import json,os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);st,_=t.staff()
    now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0);arr=(now-timedelta(hours=3)).replace(second=12);end=(now+timedelta(days=2)).replace(hour=11,minute=15,second=34)
    pet=t.write('createOwnedPet','/customer/pets','r41-other',{'pet_name':'小岚','pet_type':'cat','pet_breed':'短毛'},actor=t.customer,want=201)['pet_id']
    when=(now+timedelta(days=3)).replace(hour=10,minute=30)
    ap=t.write('createAppointment',OWN+'/appointments','r41-link',{'appointment_type':'wash','requested_start_at':when.isoformat(),'items':[{'pet_id':pet,'service_item_id':STORE}]},actor=t.customer,want=201)
    local=next(x['pet_id'] for x in t.get('getLocalCustomer','/staff/customers/'+STORE)['pets'] if x['pet_name']=='小岚')
    oldpets=t.get('listOwnedPets','/customer/pets',actor=t.customer)['items']
    def web(mode,extra=None):
        result=subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'admit-real','UI_APT_PHASE':mode,'UI_ADMIT_LOCAL':local,'UI_ADMIT_AT':arr.strftime('%Y-%m-%d %H:%M:%S'),'UI_ADMIT_END':end.strftime('%Y-%m-%d %H:%M:%S'),**(extra or {})},timeout=170)
        if result.returncode:
            rates=sql('SELECT CONCAT_WS(\'|\',b.store_pet_id,i.item_original_unit_price) FROM boarding_stay b JOIN consumption_order_item i ON i.order_item_id=b.order_item_id AND i.store_id=b.store_id ORDER BY b.store_pet_id')
            print('FAIL isolated admission evidence: saved pet and price:',repr(rates),flush=True);result.check_returncode()
    web('walkin');assert sql('SELECT COUNT(*) FROM boarding_stay')=='2' and sql('SELECT COUNT(*) FROM consumption_order')=='1'
    oid=sql('SELECT CAST(order_id AS CHAR) FROM consumption_order');staff=t.staff_order(oid,actor=st);cu=t.customer_order(oid)
    assert {(i['pet_id'],i['item_original_unit_price']) for i in cu['items']}=={(STORE,'45.25'),(pet,'68.50')} and not cu['settlements'] and not staff['settlements']
    for sid in staff['boarding_ids']:
        sr=t.get('getStaffBoarding','/staff/boardings/'+sid,actor=st);own=t.get('getOwnBoarding',OWN+'/boardings/'+sid,actor=t.customer);assert sr['boarding_status']=='in_store' and own['boarding_status']=='boarding'
        assert datetime.fromisoformat(sr['check_in_at'])==arr and datetime.fromisoformat(sr['expected_checkout_at'])==end and sr['actual_checkout_at'] is None
        assert {'boarding_location_label','boarding_health_material_refs','boarding_admission_notes','special_care'}.isdisjoint(own) and own['care_timeline']==[]
        if own['pet_id']==pet:
            assert sr['pet_id']==local and set(sr['boarding_belongings'])=={'food','bowl'}
            assert sql("SELECT CONCAT_WS('|',intake_details->>'$.boarding_location_label',intake_details->>'$.boarding_admission_check_status',intake_details->>'$.boarding_admission_notes',intake_details->>'$.boarding_health_material_status',intake_details->>'$.special_care') FROM boarding_stay WHERE boarding_id="+sid)=='B-02|unable_to_check|已与主人核对当次入住情况|unverified|当次主人说明，仅本次记录'
    assert t.get('listOwnedPets','/customer/pets',actor=t.customer)['items']==oldpets and t.get('getOwnAppointment',OWN+'/appointments/'+ap['appointment_id'],actor=t.customer)['appointment_status']=='pending'
    assert sql('SELECT COUNT(*) FROM payment_record')=='0' and sql('SELECT COUNT(*) FROM boarding_care_event')=='0'
    # A separate legitimate original booking: declining one pet is NOT a new stay or a partial fulfilment.
    other=[t.write('createOwnedPet','/customer/pets','r41-decline-'+str(n),{'pet_name':name,'pet_type':'dog','pet_breed':'混种'},actor=t.customer,want=201)['pet_id'] for n,name in enumerate(('松果','柏叶'))]
    booking=t.write('createAppointment',OWN+'/appointments','r41-original',{'appointment_type':'boarding','requested_start_at':when.isoformat(),'boarding_checkout_at':(when+timedelta(days=2)).isoformat(),'items':[{'pet_id':p} for p in other]},actor=t.customer,want=201)
    route='/staff/appointments/'+booking['appointment_id'];t.write('confirmAppointment',route+'/confirm','r41-original-confirm',{'appointment_version':booking['appointment_version']},actor=st)
    other_local=next(i['pet_id'] for i in t.get('getStaffAppointment',route,actor=st)['items'] if i['pet_name']=='柏叶')
    web('decline',{'UI_ADMIT_APT':booking['appointment_id'],'UI_ADMIT_DECLINE_LOCAL':other_local})
    audit=json.loads(sql("SELECT new_state FROM audit_log WHERE action_key='appointment.declined_boarding' AND object_type='appointment' AND object_id="+booking['appointment_id']))
    assert audit=={other_local:{'boarding_admission_check_status':'abnormal','boarding_admission_decision':'declined','boarding_admission_notes':'本次现场已沟通，不予接收'}}
    assert t.get('getStaffAppointment',route,actor=st)['appointment_status']=='cancelled' and t.get('getOwnAppointment',OWN+'/appointments/'+booking['appointment_id'],actor=t.customer)['appointment_status']=='cancelled'
    assert sql('SELECT COUNT(*) FROM boarding_stay')=='2' and sql('SELECT COUNT(*) FROM consumption_order')=='1' and sql('SELECT COUNT(*) FROM payment_record')=='0'
    print('PASS actual two-pet admission: missing or incomplete sibling focused correctly; late rate edit did not post old amounts. Real two stored stays with seconds and separate rates 45.25/68.50, single order, authorized own projections only, no checkout/charge/care or permanent pet edits. Declining one on an independent confirmed appointment cancelled that whole booking without a new order or stay.')
if __name__=='__main__':main(scenario,client_probe=None)
