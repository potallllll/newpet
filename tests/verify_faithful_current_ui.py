"""The customer home is not a payments-derived status. Test an actual wash and three separate bookings."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_m2_2_a import CHECKS
from verify_k2 import ROOT,main,http_client
from verify_faithful_home import seed
from unified_login import identity

def scenario(base,sql):
    seed(base,sql)
    api=http_client(base,set());cu=identity(api,'customer','customer');st=identity(api,'owner','staff')
    sid=sql("SELECT service_record_id FROM service_record WHERE store_id=910001 AND service_internal_status='in_progress'")
    assert sid.isdigit()
    route='/customer/stores/910001/service-records/'+sid;staff='/staff/service-records/'+sid
    row=lambda:api('getOwnService','GET',route,**cu)
    before=row();oid=before['order_id'];assert oid.isdigit() and before['service_customer_status']=='in_progress'
    def receipt():
        return sql("SELECT CONCAT(result_revision,'/',viewed_result_revision) FROM service_record WHERE service_record_id="+sid)
    def web(phase):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,check=True,timeout=110,env={**os.environ,'UI_DESIGN_SCENARIO':'current-'+phase,'UI_CURRENT_ID':sid,'UI_CURRENT_ORDER':oid})
    def still_unpaid():
        assert sql("SELECT COUNT(*) FROM payment_record WHERE order_id="+oid)=='0'
        assert sql("SELECT COUNT(*) FROM appointment WHERE store_id=910001 AND appointment_status='pending'")=='3'
    web('all');assert row()==before and receipt()=='0/0';still_unpaid()
    detail=api('getStaffService','GET',staff,**st)
    api('completeService','POST',staff+'/complete',**st,key='faithful-current-result-finish',body={'service_record_version':detail['service_record_version'],'post_service_has_new_abnormality':False,'service_summary':'毛发已梳理，已完成本次洗护。'})
    finished=row();assert finished['service_result_viewed'] is False and finished['service_result_version']=='1' and finished['media']==[] and receipt()=='1/0'
    # Add a genuinely started wash, an admitted boarding and one future confirmed
    # appointment. Preserve three original pending appointments and the unpaid original.
    now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    def post(op,route,subject,key,body,want=201):
        return api(op,'POST',route,**subject,key='r33-mixed-'+key,body=body,want=want)
    names=['云团','棉花'];pet_ids=[post('createOwnedPet','/customer/pets',cu,'pet'+str(i),{'pet_name':n,'pet_type':'cat','pet_breed':'中华田园'})['pet_id'] for i,n in enumerate(names)]
    ap=post('createAppointment','/customer/stores/910001/appointments',cu,'real-mirrors',{'appointment_type':'wash','requested_start_at':(now+timedelta(days=7)).replace(hour=10,minute=0).isoformat(),'items':[{'pet_id':p,'service_item_id':'910001'} for p in pet_ids]})
    aid=ap['appointment_id'];post('confirmAppointment','/staff/appointments/'+aid+'/confirm',st,'confirm',{'appointment_version':ap['appointment_version']},200)
    mirror=api('getLocalCustomer','GET','/staff/customers/910001',**st)['pets']
    local=[next(p['pet_id'] for p in mirror if p['pet_name']==n) for n in names]
    od=post('createQuickServiceOrder','/staff/service-orders',st,'active',{'customer_id':'910001','entry_kind':'member','items':[{'pet_id':local[0],'service_item_id':'910001','item_original_unit_price':'35.00','pre_service_check_items':CHECKS}]})
    stay=post('createBoardingOrder','/staff/boarding-orders',st,'in-store',{'customer_id':'910001','items':[{'pet_id':local[1],'item_original_unit_price':'28.00','check_in_at':(now-timedelta(hours=1)).isoformat(),'expected_checkout_at':(now+timedelta(days=2)).isoformat(),'boarding_admission_check_status':'no_obvious_issue','boarding_admission_decision':'accepted'}]})
    def siblings_unchanged():
        assert api('getOwnService','GET','/customer/stores/910001/service-records/'+od['service_record_ids'][0],**cu)['service_customer_status']=='in_progress'
        assert api('getOwnBoarding','GET','/customer/stores/910001/boardings/'+stay['boarding_ids'][0],**cu)['boarding_status']=='boarding'
        assert api('getOwnAppointment','GET','/customer/stores/910001/appointments/'+aid,**cu)['appointment_status']=='confirmed'
        assert sql('SELECT COUNT(*) FROM payment_record')=='0'
    web('mixed');assert receipt()=='1/0';siblings_unchanged()
    other=identity(api,'new','customer');founder=identity(api,'founder','customer')
    outside=post('registerOwnerStore','/owner/store',founder,'other-shop',{'store_name':'隔离另一门店','store_address':'合成地址'})['store_id']
    for who,where in ((other,route),(cu,route.replace('/910001/','/'+outside+'/'))):
        api('getOwnService','GET',where,**who,want=404,error='NOT_FOUND')
        api('acknowledgeOwnService','POST',where+'/viewed',**who,key='r33-scope-denied-'+('other' if who==other else 'store'),body={'service_result_version':'1'},want=404,error='NOT_FOUND')
    assert receipt()=='1/0'
    web('result');assert row()=={**finished,'service_result_viewed':True} and receipt()=='1/1';still_unpaid()
    web('history');assert row()=={**finished,'service_result_viewed':True} and receipt()=='1/1';still_unpaid();siblings_unchanged()
    print('PASS real customer home 3 → 4; existing in-progress wash, three unstarted bookings. Written result stays unread until explicitly opened; one acknowledgement, historical original visible on a cold second session, no duplicate acknowledgement or payment.')
if __name__=='__main__':main(scenario,client_probe=None)
