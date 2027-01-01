"""Actual isolated MySQL/Redis/Spring and real cashier save with missing TextEncoder. No production data."""
import json, subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main,http_client
from unified_login import identity
def scenario(base,sql):
 assert base.startswith('http://127.0.0.1:')
 api=http_client(base,set());s=identity(api,'owner','staff');c=identity(api,'customer','customer')
 ctx=api('getSessionContext','GET','/auth/session',**s)
 at=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=3)).replace(hour=11,minute=0,second=0,microsecond=0)
 ap=api('createAppointment','POST','/customer/stores/910001/appointments',**c,key='r70-test-appointment',body={'appointment_type':'wash','requested_start_at':at.isoformat(),'items':[{'pet_id':'910001','service_item_id':'910001'}]},want=201)
 pa='/staff/appointments/'+ap['appointment_id'];cf=api('confirmAppointment','POST',pa+'/confirm',**s,key='r70-test-confirm',body={'appointment_version':ap['appointment_version']})
 od=api('convertAppointment','POST',pa+'/convert',**s,key='r70-test-arrive',body={'appointment_version':cf['appointment_version']},want=201)
 oid=od['order']['order_id'];sid=od['service_record_ids'][0];bid=od['settlements'][0]['settlement_id'];sp='/staff/service-records/'+sid
 row=api('getStaffService','GET',sp,**s);d=api('getStaffAppointment','GET',pa,**s)
 started=api('startService','POST',sp+'/start',**s,key='r70-test-start',body={'service_record_version':row['service_record_version'],'appointment_version':d['appointment_version'],'pre_service_check_items':{'check_kind':'wash_groom',**{part:{'result':'no_obvious_issue'} for part in ('skin','ears','eyes','mouth','nails','coat')}}})
 api('completeService','POST',sp+'/complete',**s,key='r70-test-complete',body={'service_record_version':started['service_record_version'],'post_service_has_new_abnormality':False})
 assert sql('SELECT COUNT(*) FROM payment_record WHERE settlement_id='+bid)=='0'
 entered=(datetime.now(timezone(timedelta(hours=8)))-timedelta(minutes=2)).replace(second=0,microsecond=0)
 params={'base':base,'token':s['token'],'context':ctx,'order':oid,'settlement':bid,'day':entered.strftime('%Y-%m-%d'),'time':entered.strftime('%H:%M')}
 p=subprocess.run(['node',str(ROOT/'tests/verify_r70_payment_replay.cjs')],cwd=ROOT,input=json.dumps(params),text=True,capture_output=True,check=True,timeout=60)
 r=json.loads(p.stdout);assert r['http_receipts']==2 and r['same_key']
 assert sql('SELECT COUNT(*) FROM payment_record WHERE settlement_id='+bid)=='1'
 assert sql('SELECT CONCAT_WS(\'|\',COUNT(*),SUM(payment_amount)) FROM payment_split WHERE payment_record_id='+r['payment_record_id'])=='1|'+r['amount']
 assert sql("SELECT COUNT(*) FROM idempotency_record WHERE scope_kind='store' AND action_key='payment.initial."+bid+"'")=='1'
 staff=api('getStaffSettlement','GET','/staff/orders/'+oid+'/settlements/'+bid,**s);customer=api('getOwnOrder','GET','/customer/stores/910001/orders/'+oid,**c)
 assert staff['paid_amount']==customer['order']['paid_amount']==r['amount'] and staff['settlement_status']=='paid'
 print('PASS actual isolated original cashier without TextEncoder; lost success+same-key replay, 2 HTTP receipts/1 payment_record/1 split/1 idempotency row; staff/customer authoritative paid amount '+r['amount'])
if __name__=='__main__':main(scenario,client_probe=None)
