"""ST32 member walk-in: a real two-pet same-owner order, real inspections, no automatic payment."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);clerk,staff_id=t.staff()
    pet=t.write('createOwnedPet','/customer/pets','r39-second',{'pet_name':'小鸽','pet_type':'cat','pet_breed':'中华田园'},actor=t.customer,want=201)['pet_id']
    when=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=4)).replace(hour=10,minute=30,second=0,microsecond=0)
    booking=t.write('createAppointment',OWN+'/appointments','r39-synthetic-customer-mirror',{'appointment_type':'wash','requested_start_at':when.isoformat(),'items':[{'pet_id':pet,'service_item_id':STORE}]},actor=t.customer,want=201)
    assert sql('SELECT COUNT(*) FROM consumption_order')=='0'
    attempted=subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'walkin-two-pets'},timeout=180)
    if attempted.returncode:
        counts=sql('SELECT COUNT(*) FROM consumption_order')
        notes=sql("SELECT JSON_UNQUOTE(JSON_EXTRACT(start_check,'$.eyes.note')) FROM service_record WHERE store_id=910001 AND store_pet_id=910001")
        print('FAIL isolated walk-in evidence: committed orders:',counts,'; original pet inspection note:',notes,flush=True)
        attempted.check_returncode()
    assert sql('SELECT COUNT(*) FROM consumption_order')=='1' and sql('SELECT COUNT(*) FROM service_record')=='2' and sql('SELECT COUNT(*) FROM payment_record')=='0'
    oid=sql('SELECT CAST(order_id AS CHAR) FROM consumption_order')
    staff=t.staff_order(oid,actor=clerk);own=t.customer_order(oid)
    assert staff['order']['order_id']==own['order']['order_id']==oid and own['order']['original_receivable_amount']=='107.75' and own['order']['paid_amount']=='0.00'
    assert {(i['pet_id'],i['service_item_id'],i['item_original_unit_price']) for i in own['items']}=={(STORE,STORE,'42.25'),(pet,'910002','65.50')}
    records={t.get('getOwnService',OWN+'/service-records/'+sid,actor=t.customer)['pet_id']:sid for sid in staff['service_record_ids']}
    for owner_pet,sid in records.items():
        r=t.get('getStaffService','/staff/service-records/'+sid,actor=clerk);c=t.get('getOwnService',OWN+'/service-records/'+sid,actor=t.customer)
        assert r['service_internal_status']==c['service_customer_status']=='in_progress'
        assert set(r['pre_service_check_items'])>={'skin','ears','eyes','mouth','nails','coat'}
        assert sql('SELECT CAST(service_started_by AS CHAR) FROM service_record WHERE service_record_id='+sid)==staff_id
        if owner_pet==STORE:
            assert r['pre_service_check_items']['eyes']['result']=='abnormal' and r['pre_service_check_items']['eyes']['note']=='与主人现场复核眼周现状' and r['pre_service_check_items']['owner_decision']=='continue'
        else:assert r['pre_service_check_items']['eyes']['result']=='no_obvious_issue'
        assert 'pre_service_check_items' not in c
    assert sql("SELECT COUNT(*) FROM outbox_event WHERE event_type='service.start'")=='2'
    assert t.get('getOwnAppointment',OWN+'/appointments/'+booking['appointment_id'],actor=t.customer)['appointment_status']=='pending'
    print('PASS actual two-pet member walk-in: no order during selection/arrival/unfinished checks; only one deliberate POST after original same-visit check. Two services started by the real clerk on distinct pets, six actual checks each, one recorded customer decision. Original 42.25 + 65.50, both views 107.75, no payment and no unrelated appointment conversion.')
if __name__=='__main__':main(scenario,client_probe=None)
