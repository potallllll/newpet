"""Today's real wall clock, two explicit staff decisions and a separate cancellation. Fresh loopback data only."""
import os,subprocess,time
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main,http_client
from unified_login import identity
def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:')
    api=http_client(base,set());cu=identity(api,'customer','customer');staff=identity(api,'owner','staff')
    zone=timezone(timedelta(hours=8))
    conf=api('getBusinessSettings','GET','/owner/business-settings',**staff)
    api('replaceBusinessSettings','PUT','/owner/business-settings',**staff,key='r19-fixture-hours',body={**conf,'store_business_hours':[{'weekday':i,'local_start':'00:00','local_end':'23:59'} for i in range(1,8)],'store_temporary_closures':[]})
    def book(key,offset=55):
        target=(datetime.now(zone)+timedelta(seconds=offset)).replace(microsecond=0)
        # At the last minute of a business day the whole-day range excludes 23:59.
        if target.hour==23 and target.minute==59:target=(target+timedelta(minutes=1)).replace(second=2)
        ap=api('createAppointment','POST','/customer/stores/910001/appointments',**cu,key='r19-'+key,body={'appointment_type':'wash','requested_start_at':target.isoformat(),'items':[{'pet_id':'910001','service_item_id':'910001'}]},want=201)
        return ap['appointment_id'],target
    def phase(name,id,at):
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'verified-arrival','UI_APT_PHASE':name,'UI_APT_ID':id,'UI_APT_AT':at.isoformat()},check=True,timeout=175)
    def dual(id):
        return [api('getOwnAppointment','GET','/customer/stores/910001/appointments/'+id,**cu),api('getStaffAppointment','GET','/staff/appointments/'+id,**staff)]
    def no_order(id):
        assert sql('SELECT COUNT(*) FROM consumption_order WHERE appointment_id='+id)=='0'
    # If CI starts just before Beijing midnight, wait rather than mislabelling tomorrow a "today" screen.
    now=datetime.now(zone);midnight=(now+timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0)
    if (midnight-now).total_seconds()<130:time.sleep((midnight-now).total_seconds()+1)
    m,slot=book('today');phase('today-confirm',m,slot)
    assert all(r['appointment_status']=='confirmed' for r in dual(m));no_order(m)
    api('markAppointmentNoShow','POST','/staff/appointments/'+m+'/mark-no-show',**staff,key='r19-before-time',body={'appointment_version':'2'},want=409,error='STATE_CONFLICT')
    phase('clock-only',m,slot)
    assert datetime.now(zone)>=slot
    assert all(r['appointment_status']=='confirmed' and not r.get('appointment_cancel_reason') for r in dual(m))
    assert sql('SELECT appointment_status FROM appointment WHERE appointment_id='+m)=='confirmed';no_order(m)
    phase('no-show',m,slot)
    assert all(r['appointment_status']=='cancelled' and r['appointment_cancel_reason']=='no_show' for r in dual(m))
    assert sql("SELECT HEX(audit_reason) FROM audit_log WHERE action_key='appointment.mark_no_show' AND object_id="+m)=='本次隔离联调已逐项核实'.encode().hex().upper()
    no_order(m)
    def confirmed(id):return api('confirmAppointment','POST','/staff/appointments/'+id+'/confirm',**staff,key='r19-confirm-'+id,body={'appointment_version':'1'})
    aid,at=book('arrived',300);confirmed(aid);phase('arrival-back',aid,at);no_order(aid)
    phase('arrival-open',aid,at)
    assert sql('SELECT COUNT(*) FROM consumption_order WHERE appointment_id='+aid)=='1'
    order=sql('SELECT order_id FROM consumption_order WHERE appointment_id='+aid)
    assert sql("SELECT CONCAT_WS('|',COUNT(*),MIN(service_internal_status),SUM(service_started_at IS NOT NULL)) FROM service_record WHERE order_id="+order)=='1|not_started|0'
    assert sql('SELECT settlement_status FROM order_settlement WHERE order_id='+order)=='pending'
    staff_order=api('getStaffOrder','GET','/staff/orders/'+order,**staff);assert len(staff_order['service_record_ids'])==1
    sid=staff_order['service_record_ids'][0]
    own=api('getOwnService','GET','/customer/stores/910001/service-records/'+sid,**cu)
    assert own['service_record_id']==sid and not own.get('service_started_at') and own['service_result_viewed'] is False
    # Third, distinct row: cancelling an appointment must not cancel the service in the second row.
    cid,ct=book('cancel',360);confirmed(cid);phase('cancel',cid,ct)
    assert all(r['appointment_status']=='cancelled' and r.get('appointment_cancel_reason')!='no_show' for r in dual(cid));no_order(cid)
    assert sql("SELECT service_internal_status FROM service_record WHERE service_record_id="+sid)=='not_started'
    print('PASS real near-term booking: early no-show rejected, real wall time crossed without an automatic write; actual staff confirmation and audit. Arrival review/back makes no order, affirmative arrival creates one unopened unpaid service, visible to both roles. Independent cancellation leaves the prior service untouched.')
if __name__=='__main__':main(scenario,client_probe=None)
