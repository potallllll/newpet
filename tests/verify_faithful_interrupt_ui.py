"""ST43/44: commit a real interruption, separately review the actual *whole* order fee. No settlement/payment bypass."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main
from verify_m2_2_a import CHECKS
from verify_m3_1_b import Shop,STORE,OWN

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);clerk,_=t.staff()
    def make(key,pets):
        return t.write('createQuickServiceOrder','/staff/service-orders','r40-'+key,{'customer_id':STORE,'entry_kind':'member','items':[{'pet_id':p,'service_item_id':STORE,'item_original_unit_price':'80.00','pre_service_check_items':CHECKS} for p in pets]},actor=clerk,want=201)
    def web(mode,sid,oid):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'interruption-actual','UI_APT_PHASE':mode,'UI_STOP_ID':sid,'UI_STOP_ORDER':oid},check=True,timeout=165)
    first=make('single',[STORE]);oid=first['order']['order_id'];sid,=first['service_record_ids'];batch,=first['settlements']
    def facts():
        row=t.get('getStaffService','/staff/service-records/'+sid,actor=clerk);c=t.get('getOwnService',OWN+'/service-records/'+sid,actor=t.customer)
        staff=t.get('getStaffSettlement','/staff/orders/'+oid+'/settlements/'+batch['settlement_id'],actor=clerk);customer=t.customer_order(oid)
        assert row['service_internal_status']==c['service_customer_status'] and customer['order']['original_receivable_amount']==staff['original_receivable_amount']=='80.00'
        assert customer['order']['final_receivable_amount']==staff['final_receivable_amount'] and staff['paid_amount']=='0.00' and sql('SELECT COUNT(*) FROM payment_record')=='0'
        return row,c,staff
    assert facts()[0]['service_internal_status']=='in_progress'
    web('stop',sid,oid);sr,c,original=facts();assert sr['service_internal_status']=='interrupted' and sr['service_completed_at'] is None
    assert c['service_summary'] is None and c['media']==[] and c['service_result_version'] is None and c['service_result_viewed'] is False
    assert original['final_receivable_amount'] is None and sql('SELECT final_receivable_amount IS NULL FROM order_settlement WHERE settlement_id='+batch['settlement_id'])=='1'
    assert sql("SELECT COUNT(*) FROM outbox_event WHERE subject_id="+sid+" AND event_type IN ('service.interrupt','service.complete')")=='0'
    assert sql("SELECT COUNT(*) FROM audit_log WHERE object_type='service_record' AND object_id="+sid+" AND action_key='service.interrupt'")=='1'
    web('price',sid,oid);sr1,c1,updated=facts();assert sr1['service_internal_status']=='interrupted' and c1==c and updated['final_receivable_amount']=='38.00'
    assert int(updated['order_amount_version'])==int(original['order_amount_version'])+1 and sql('SELECT CAST(final_receivable_amount AS CHAR) FROM order_settlement WHERE settlement_id='+batch['settlement_id'])=='38.00'
    assert sql("SELECT COUNT(*) FROM audit_log WHERE object_type='order_settlement' AND object_id="+batch['settlement_id']+" AND action_key='settlement.adjust'")=='1'
    p=t.write('createOwnedPet','/customer/pets','r40-sibling',{'pet_name':'杉杉','pet_type':'cat','pet_breed':'短毛'},actor=t.customer,want=201)['pet_id']
    future=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=4)).replace(hour=9,minute=50,second=0,microsecond=0)
    t.write('createAppointment',OWN+'/appointments','r40-association',{'appointment_type':'wash','requested_start_at':future.isoformat(),'items':[{'pet_id':p,'service_item_id':STORE}]},actor=t.customer,want=201)
    mirror=next(x['pet_id'] for x in t.get('getLocalCustomer','/staff/customers/'+STORE)['pets'] if x['pet_name']=='杉杉')
    multi=make('multi',[STORE,mirror]);mo=multi['order']['order_id'];mids={t.get('getOwnService',OWN+'/service-records/'+i,actor=t.customer)['pet_id']:i for i in multi['service_record_ids']}
    web('mixed',mids[STORE],mo)
    assert t.get('getOwnService',OWN+'/service-records/'+mids[STORE],actor=t.customer)['service_customer_status']=='interrupted'
    assert t.get('getOwnService',OWN+'/service-records/'+mids[p],actor=t.customer)['service_customer_status']=='in_progress'
    assert t.customer_order(mo)['order']['final_receivable_amount'] is None and sql('SELECT COUNT(*) FROM payment_record')=='0'
    assert sql("SELECT COUNT(*) FROM audit_log WHERE object_type='order_settlement' AND object_id="+multi['settlements'][0]['settlement_id']+" AND action_key='settlement.adjust'")=='0'
    print('PASS real interruption without remark or photo: cancelled review wrote nothing; one actual stop, no completion report/notification/payment. Optional ¥38 draft was not a ledger entry; independent session explicitly saved whole original fee once while leaving status interrupted. Mixed order sibling still working and no per-pet fee or premature payment.')
if __name__=='__main__':main(scenario,client_probe=None)
