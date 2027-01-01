"""True two-pet service order, staff screen actions, independent SQL and customer projections."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main,http_client
from unified_login import identity
def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');api=http_client(base,set());cu=identity(api,'customer','customer');st=identity(api,'owner','staff')
    svc=api('createServiceItem','POST','/owner/service-items',**st,key='r21-catalogue-care',body={'business_item_category':'other','service_item_name':'足部护理','reference_price':'15.00'},want=201)
    join=identity(api,'join','customer');inv=api('createStaffInvitation','POST','/owner/staff-invitations',**st,key='r21-invite',body={},want=201)
    api('acceptStaffInvitation','POST','/staff-invitations/accept',**join,key='r21-accept',body={'invite_token':inv['invite_token'],'staff_display_name':'服务复核员'})
    actual_employee=identity(api,'join','staff');ctx=api('getSessionContext','GET','/auth/session',**actual_employee)
    assert ctx['staff_context']['role_key']=='store_staff' and ctx['staff_context']['store_id']=='910001'
    pet=api('createOwnedPet','POST','/customer/pets',**cu,key='r21-cust-pet',body={'pet_name':'青栗','pet_type':'cat'},want=201)
    at=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=3)).replace(hour=11,minute=25,second=0,microsecond=0)
    ap=api('createAppointment','POST','/customer/stores/910001/appointments',**cu,key='r21-appointment',body={'appointment_type':'wash','requested_start_at':at.isoformat(),'items':[{'pet_id':'910001','service_item_id':'910001'},{'pet_id':pet['pet_id'],'service_item_id':'910002'}]},want=201)
    path='/staff/appointments/'+ap['appointment_id'];confirmed=api('confirmAppointment','POST',path+'/confirm',**st,key='r21-confirm',body={'appointment_version':ap['appointment_version']})
    od=api('convertAppointment','POST',path+'/convert',**st,key='r21-controlled-arrival',body={'appointment_version':confirmed['appointment_version']},want=201)
    oid=od['order']['order_id']
    sv=od['service_record_ids'];assert len(sv)==2
    def dual(id):return api('getStaffService','GET','/staff/service-records/'+id,**st),api('getOwnService','GET','/customer/stores/910001/service-records/'+id,**cu)
    sid=next(i for i in sv if dual(i)[1]['pet_id']=='910001');sib=next(i for i in sv if i!=sid)
    def browser(phase):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,check=True,timeout=180,env={**os.environ,'UI_DESIGN_SCENARIO':'faithful-service','UI_APT_PHASE':phase,'UI_SVC_ID':sid,'UI_SIBLING_ID':sib})
    def check_sibling():
        other,customer=dual(sib);assert other['service_internal_status']=='not_started' and customer['service_customer_status']=='pending'
        assert sql('SELECT COUNT(*) FROM payment_record p JOIN order_settlement t USING(settlement_id) WHERE t.order_id='+oid)=='0'
    browser('start')
    a,c=dual(sid);check_sibling();assert a['service_internal_status']=='in_progress' and c['service_customer_status']=='in_progress' and not c['service_result_viewed']
    assert sql('SELECT CAST(service_started_by AS CHAR) FROM service_record WHERE service_record_id='+sid)==ctx['staff_context']['staff_id']
    assert a['pre_service_check_items']['eyes']['note']=='与主人当面核对眼周情况' and a['pre_service_check_items']['owner_decision']=='continue'
    assert sql("SELECT JSON_UNQUOTE(JSON_EXTRACT(start_check,'$.eyes.result')) FROM service_record WHERE service_record_id="+sid)=='abnormal'
    browser('customer-home');a,c=dual(sid);check_sibling()
    assert c['service_customer_status']=='in_progress' and c['service_result_viewed'] is False
    browser('care');a,c=dual(sid);check_sibling()
    cur=api('getStaffOrder','GET','/staff/orders/'+oid,**st);own=api('getOwnOrder','GET','/customer/stores/910001/orders/'+oid,**cu)
    item=next(i for i in cur['items'] if i['service_item_id']==svc['service_item_id'])
    assert item['item_name']=='足部护理' and item['item_original_unit_price']=='15.00' and len(cur['service_record_ids'])==2
    assert any(i['item_name']=='足部护理' and i['item_original_amount']=='15.00' for i in own['items'])
    assert sql("SELECT COUNT(*) FROM consumption_order_item WHERE order_id="+oid+" AND service_item_id="+svc['service_item_id'])=='1'
    browser('finish');a,c=dual(sid);check_sibling()
    assert a['service_internal_status']=='completed' and c['service_customer_status']=='completed' and c['service_summary']=='梳理完毕，请关注眼周' and c['service_result_viewed'] is False
    assert sql("SELECT CONCAT_WS('|',service_internal_status,result_revision,viewed_result_revision) FROM service_record WHERE service_record_id="+sid)=='completed|1|0'
    browser('edit');a,c=dual(sid);check_sibling()
    assert c['service_summary']=='已复核普通说明' and a['service_summary']==c['service_summary']
    assert sql("SELECT COUNT(*) FROM outbox_event WHERE event_type='service.complete' AND subject_id="+sid)=='1'
    browser('reopen');a,c=dual(sid);check_sibling();assert a['service_internal_status']=='in_progress' and c['service_result_version'] is None and c['service_summary'] is None
    assert sql("SELECT COUNT(*) FROM audit_log WHERE object_id="+sid+" AND audit_reason='同宠原单重新核对'")=='1'
    assert sql('SELECT COUNT(*) FROM payment_record')=='0'
    print('PASS true staff check-to-start, actual one-pet care add-on, explicit recheck/finish, ordinary edit without second completion notification, unpaid reopen. Own/staff GET and SQL agree; untouched sibling remains not started, no payment.')
if __name__=='__main__':main(scenario,client_probe=None)
