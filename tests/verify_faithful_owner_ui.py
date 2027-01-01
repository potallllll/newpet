"""Separate the real staff affiliation gate and default-closed customer coupon code. Verify owner settings under temporary DB only."""
import json,os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main,http_client
from unified_login import identity
def scenario(base,sql):
 assert base.startswith('http://127.0.0.1:');api=http_client(base,set());owner=identity(api,'owner','staff');cust=identity(api,'customer','customer');applicant=identity(api,'join','customer')
 invite=api('createStaffInvitation','POST','/owner/staff-invitations',**owner,key='r22-join-existing',body={},want=201)
 joined=api('acceptStaffInvitation','POST','/staff-invitations/accept',**applicant,key='r22-join',body={'invite_token':invite['invite_token'],'staff_display_name':'验收店员'})
 sid=joined['staff_id'];staff=identity(api,'join','staff')
 api('createStaffInvitation','POST','/owner/staff-invitations',**staff,key='r22-regular-guard',body={},want=403,error='ACTION_FORBIDDEN')
 api('createStaffInvitation','POST','/owner/staff-invitations',**cust,key='r22-customer-guard',body={},want=403,error='APP_AUDIENCE_MISMATCH')
 benefit={'invite_code_content_type':'service_activity','service_item_id':'910001','invite_code_activity_description':'隔离验收不发放'}
 api('createInviteCode','POST','/owner/invite-codes',**owner,key='r22-closed-benefit',body=benefit,want=404,error='NOT_FOUND')
 assert sql('SELECT COUNT(*) FROM invite_code')=='0'
 zone=timezone(timedelta(hours=8));day=(datetime.now(zone)+timedelta(days=5)).replace(hour=11,minute=0,second=0,microsecond=0)
 def web(mode):
  subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'owner-fidelity','UI_APT_PHASE':mode,'UI_OWNER_DAY':day.date().isoformat()},check=True,timeout=160)
 def directory():return api('listStoreStaff','GET','/owner/staff',**owner)['items']
 def employment(status):assert sql("SELECT staff_status FROM staff WHERE staff_id="+sid)==status
 count=int(sql('SELECT COUNT(*) FROM staff_invitation'));web('read-invite')
 assert int(sql('SELECT COUNT(*) FROM staff_invitation'))==count+1 and sql('SELECT COUNT(*) FROM invite_code')=='0'
 assert sql('SELECT TIMESTAMPDIFF(HOUR,created_at,staff_invitation_expires_at) FROM staff_invitation ORDER BY staff_invitation_id DESC LIMIT 1')=='12'
 web('regular');web('disable');employment('disabled')
 api('getStaffWorkbench','GET','/staff/workbench',**staff,want=401,error='SESSION_REVOKED')
 person=identity(api,'join','customer');customer_account=api('getSessionContext','GET','/auth/session',**person);assert not customer_account.get('staff_context')
 api('listOwnedPets','GET','/customer/pets',**person)
 web('restore');employment('active');api('getStaffWorkbench','GET','/staff/workbench',**staff,want=401,error='SESSION_REVOKED')
 assert identity(api,'join','staff')['audience']=='staff'
 web('remove');employment('removed');assert not any(r['staff_id']==sid for r in directory())
 personal=identity(api,'join','customer');assert api('getSessionContext','GET','/auth/session',**personal)['platform_user_id']==customer_account['platform_user_id']
 def publics():return api('listPublicAppointmentServices','GET','/stores/910001/appointment-services')['items']
 def book(key,service,at,**extra):
  return api('createAppointment','POST','/customer/stores/910001/appointments',**cust,key='r22-'+key,body={'appointment_type':'wash','requested_start_at':at.isoformat(),'items':[{'pet_id':'910001','service_item_id':service}]},**extra)
 def confirm(ap,k):return api('confirmAppointment','POST','/staff/appointments/'+ap['appointment_id']+'/confirm',**owner,key=k,body={'appointment_version':ap['appointment_version']})
 pre=book('old-confirmed','910001',day,want=201);confirmed=confirm(pre,'r22-preconfirmed')
 web('hours')
 hours=api('getBusinessSettings','GET','/owner/business-settings',**owner);pub=api('getPublicBusinessHours','GET','/stores/910001/business-hours')
 assert len(hours['store_temporary_closures'])==1 and hours['store_temporary_closures']==pub['store_temporary_closures'] and hours['store_business_hours']==pub['store_business_hours']
 assert sql("SELECT JSON_LENGTH(store_temporary_closures) FROM store WHERE store_id=910001")=='1'
 assert api('getOwnAppointment','GET','/customer/stores/910001/appointments/'+pre['appointment_id'],**cust)['appointment_status']=='confirmed'
 book('closure-reject','910001',day,want=422,error='STORE_NOT_OPEN')
 counter=api('createServiceItem','POST','/owner/service-items',**owner,key='r22-care-category',body={'business_item_category':'other','service_item_name':'店内护理验收','reference_price':'22.50'},want=201)
 assert not any(r['service_item_id']==counter['service_item_id'] for r in publics())
 web('item-create');prod=next(r for r in publics() if r['service_item_name']=='护毛验收');iid=prod['service_item_id'];assert prod['reference_price']=='83.50'
 later=day+timedelta(days=1);old=book('approved-item',iid,later,want=201);version=confirm(old,'r22-order-confirm')
 web('item-edit');assert next(r for r in publics() if r['service_item_id']==iid)['reference_price']=='90.00'
 web('item-disable');assert not any(r['service_item_id']==iid for r in publics())
 book('disabled-refused',iid,later+timedelta(days=1),want=404,error='NOT_FOUND')
 # The pre-existing, approved revision still owns its original service and price.
 original=api('convertAppointment','POST','/staff/appointments/'+old['appointment_id']+'/convert',**owner,key='r22-old-priced',body={'appointment_version':version['appointment_version']},want=201)
 assert original['items'][0]['item_original_unit_price']=='83.50'
 web('item-restore');assert next(r for r in publics() if r['service_item_id']==iid)['reference_price']=='90.00'
 assert sql('SELECT item_original_unit_price FROM consumption_order_item WHERE order_id='+original['order']['order_id'])=='83.50'
 print('PASS separate benefit-code gate HTTP 404/zero rows, genuine 12-hour employee invitation once from owner only, disabled/removed employee token invalid but retained customer identity; future closure visible in public hours without cancelling a confirmed booking; create/edit/disable/restore real service price, original approved ¥83.50 remains.')
if __name__=='__main__':main(scenario,client_probe=None)
