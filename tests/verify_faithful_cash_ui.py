"""Original service receivable, hold/contact, offline collection. No real payments, server or private data."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main,http_client
from unified_login import identity
def scenario(base,sql):
 assert base.startswith('http://127.0.0.1:');api=http_client(base,set());o=identity(api,'owner','staff');cu=identity(api,'customer','customer')
 j=identity(api,'join','customer');i=api('createStaffInvitation','POST','/owner/staff-invitations',**o,key='r23-invite',body={},want=201)
 api('acceptStaffInvitation','POST','/staff-invitations/accept',**j,key='r23-join',body={'invite_token':i['invite_token'],'staff_display_name':'收银复核员'});st=identity(api,'join','staff')
 assert api('getSessionContext','GET','/auth/session',**st)['staff_context']['role_key']=='store_staff'
 at=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=3)).replace(hour=11,minute=25,second=0,microsecond=0)
 ap=api('createAppointment','POST','/customer/stores/910001/appointments',**cu,key='r23-appointment',body={'appointment_type':'wash','requested_start_at':at.isoformat(),'items':[{'pet_id':'910001','service_item_id':'910001'}]},want=201)
 path='/staff/appointments/'+ap['appointment_id'];cf=api('confirmAppointment','POST',path+'/confirm',**st,key='r23-confirm',body={'appointment_version':ap['appointment_version']})
 od=api('convertAppointment','POST',path+'/convert',**st,key='r23-arrive',body={'appointment_version':cf['appointment_version']},want=201)
 oid=od['order']['order_id'];service=od['service_record_ids'][0];bid=od['settlements'][0]['settlement_id'];spath='/staff/service-records/'+service
 row=api('getStaffService','GET',spath,**st);detail=api('getStaffAppointment','GET',path,**st)
 started=api('startService','POST',spath+'/start',**st,key='r23-start',body={'service_record_version':row['service_record_version'],'appointment_version':detail['appointment_version'],'pre_service_check_items':{'check_kind':'wash_groom',**{part:{'result':'no_obvious_issue'} for part in ('skin','ears','eyes','mouth','nails','coat')}}})
 api('completeService','POST',spath+'/complete',**st,key='r23-complete',body={'service_record_version':started['service_record_version'],'post_service_has_new_abnormality':False,'service_summary':'原服务已完成'})
 entered=(datetime.now(timezone(timedelta(hours=8)))-timedelta(minutes=2)).replace(second=0,microsecond=0)
 def web(mode):subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],env={**os.environ,'UI_DESIGN_SCENARIO':'cash-original','UI_APT_PHASE':mode,'UI_CASH_ORDER':oid,'UI_CASH_DAY':entered.strftime('%Y-%m-%d'),'UI_CASH_TIME':entered.strftime('%H:%M')},check=True,timeout=160,cwd=ROOT)
 def state(n,paid,hold):
  s=api('getStaffSettlement','GET','/staff/orders/'+oid+'/settlements/'+bid,**st);b=api('getOwnOrder','GET','/customer/stores/910001/orders/'+oid,**cu)
  assert s['order_id']==oid and s['final_receivable_amount']==n and s['original_receivable_amount']=='80.00' and s['order_on_hold'] is hold and s['paid_amount']==paid
  assert b['order']['original_receivable_amount']=='80.00' and b['order']['final_receivable_amount']==n and b['order']['paid_amount']==paid and b['items'][0]['item_original_unit_price']=='80.00'
  expected='0' if paid=='0.00' else '1';assert sql('SELECT COUNT(*) FROM payment_record WHERE settlement_id='+bid)==expected
  assert sql('SELECT CONCAT_WS(\'|\',original_receivable_amount,final_receivable_amount,(SELECT COALESCE(SUM(p.total_payment_amount),0.00) FROM payment_record p WHERE p.settlement_id=s.settlement_id)) FROM order_settlement s WHERE s.settlement_id='+bid)=='80.00|'+n+'|'+paid
  return s,b
 state('80.00','0.00',False);web('customer-unpaid');state('80.00','0.00',False)
 web('price');st1,_=state('67.25','0.00',False);assert st1['manual_adjustment_amount']=='-12.75'
 web('hold');held,_=state('67.25','0.00',True);assert held['order_held_at']
 web('contact');contact,own=state('67.25','0.00',True);assert contact['order_held_at']==held['order_held_at']
 assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='settlement.hold_contact' AND object_id="+bid)=='1' and '按门店原单核对' not in str(own)
 assert sql("SELECT JSON_UNQUOTE(JSON_EXTRACT(new_state,'$.order_collection_note')) FROM audit_log WHERE action_key='settlement.hold_contact' AND object_id="+bid)=='按门店原单核对'
 contact_clock=sql("SELECT JSON_UNQUOTE(JSON_EXTRACT(new_state,'$.order_collection_contacted_at')) FROM audit_log WHERE action_key='settlement.hold_contact' AND object_id="+bid)
 assert datetime.fromisoformat(contact_clock)==entered,(contact_clock,entered.isoformat())
 web('release');released,_=state('67.25','0.00',False);assert released['order_held_at']==held['order_held_at'] and released['order_hold_released_at']
 old_audits=sql("SELECT COUNT(*) FROM audit_log WHERE action_key LIKE 'settlement.hold%' AND object_id="+bid)
 web('released-list');again,_=state('67.25','0.00',False);assert again==released and sql("SELECT COUNT(*) FROM audit_log WHERE action_key LIKE 'settlement.hold%' AND object_id="+bid)==old_audits
 web('pay');receipt,own=state('67.25','67.25',False);assert receipt['settlement_status']=='paid' and own['order']['payment_status']=='paid'
 assert sql("SELECT CONCAT_WS('|',p.payment_method,p.payment_amount) FROM payment_split p JOIN payment_record r USING(payment_record_id) WHERE r.settlement_id="+bid)=='cash|67.25'
 assert sql("SELECT DATE_FORMAT(payment_occurred_at,'%Y-%m-%dT%H:%i:%s') FROM payment_record WHERE settlement_id="+bid)==entered.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
 web('customer-paid');state('67.25','67.25',False)
 assert api('getOwnService','GET','/customer/stores/910001/service-records/'+service,**cu)['service_summary']=='原服务已完成'
 first_oid,first_bid=oid,bid
 other=api('createAppointment','POST','/customer/stores/910001/appointments',**cu,key='r23-free-appointment',body={'appointment_type':'wash','requested_start_at':(at+timedelta(days=1)).isoformat(),'items':[{'pet_id':'910001','service_item_id':'910001'}]},want=201)
 path='/staff/appointments/'+other['appointment_id'];cf=api('confirmAppointment','POST',path+'/confirm',**st,key='r23-free-confirm',body={'appointment_version':other['appointment_version']})
 od=api('convertAppointment','POST',path+'/convert',**st,key='r23-free-arrival',body={'appointment_version':cf['appointment_version']},want=201)
 oid=od['order']['order_id'];bid=od['settlements'][0]['settlement_id'];sid=od['service_record_ids'][0];sp='/staff/service-records/'+sid
 pre=api('getStaffService','GET',sp,**st);d=api('getStaffAppointment','GET',path,**st)
 b=api('startService','POST',sp+'/start',**st,key='r23-free-start',body={'service_record_version':pre['service_record_version'],'appointment_version':d['appointment_version'],'pre_service_check_items':{'check_kind':'wash_groom',**{part:{'result':'no_obvious_issue'} for part in ('skin','ears','eyes','mouth','nails','coat')}}})
 api('completeService','POST',sp+'/complete',**st,key='r23-free-complete',body={'service_record_version':b['service_record_version'],'post_service_has_new_abnormality':False})
 web('zero-adjust');z,_=state('0.00','0.00',False);assert z['settlement_status']=='pending'
 web('waive');z,oz=state('0.00','0.00',False);assert z['settlement_status']=='waived' and oz['order']['payment_status']=='waived'
 assert sql('SELECT COUNT(*) FROM payment_record WHERE settlement_id='+first_bid)=='1' and sql('SELECT COUNT(*) FROM payment_record WHERE settlement_id='+bid)=='0'
 print('PASS second original: a zero receivable alone stayed pending; explicit required waiver reason, actual waived status, no fabricated zero payment and first paid receipt preserved.')
 print('PASS independent customer and regular employee: 80.00 original, reviewed 67.25 receivable, one hold/manual contact/release, single real cash ledger row 67.25, zero accidental collection, no private notice in customer order or altered service.')
if __name__=='__main__':main(scenario,client_probe=None)
