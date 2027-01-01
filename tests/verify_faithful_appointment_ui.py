"""Two roles, same actual booking. Captures true data/proposal decisions rather than local preview buttons."""
import os,subprocess
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main,http_client
from unified_login import identity
def scenario(base,sql):
    assert base.startswith("http://127.0.0.1:")
    api=http_client(base,set());cu=identity(api,'customer','customer');st=identity(api,'owner','staff')
    zone=timezone(timedelta(hours=8));slot=(datetime.now(zone)+timedelta(days=3)).replace(hour=10,minute=30,second=0,microsecond=0)
    ap=api('createAppointment','POST','/customer/stores/910001/appointments',**cu,key='faithful-ui-real-appointment',body={'appointment_type':'wash','requested_start_at':slot.isoformat(),'items':[{'pet_id':'910001','service_item_id':'910001'}]},want=201)
    aid=ap['appointment_id'];cpath='/customer/stores/910001/appointments/'+aid;spath='/staff/appointments/'+aid
    def verify(status,confirmed,proposed=None):
        customer=api('getOwnAppointment','GET',cpath,**cu);staff=api('getStaffAppointment','GET',spath,**st)
        for row in (customer,staff):
            assert row['appointment_id']==aid and row['appointment_status']==status
            if confirmed:assert datetime.fromisoformat(row['confirmed_start_at'])==confirmed
            else:assert row['confirmed_start_at'] is None
            if proposed:
                assert datetime.fromisoformat(row['active_proposal']['requested_start_at'])==proposed
                if status=='awaiting_customer':assert row['active_proposal']['store_response_reason']=='经当面核对建议次日到店'
            else:assert not row.get('active_proposal')
        assert sql('SELECT appointment_status FROM appointment WHERE appointment_id='+aid)==('confirmed' if proposed else status)
        pending=sql("SELECT COUNT(*) FROM appointment_revision WHERE appointment_id="+aid+" AND revision_kind='change' AND revision_status='pending'")
        assert pending==('1' if proposed else '0')
        if proposed:
            assert sql("SELECT CONCAT_WS('|',initiated_by_type,DATE_FORMAT(proposed_start_at,'%Y-%m-%dT%H:%i:%s')) FROM appointment_revision WHERE appointment_id="+aid+" AND revision_kind='change' AND revision_status='pending'")==('customer' if status=='awaiting_store' else 'staff')+'|'+proposed.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
        assert sql('SELECT COUNT(*) FROM consumption_order WHERE appointment_id='+aid)=='0'
    def actual(phase,desired):
        out={**os.environ,'UI_DESIGN_SCENARIO':'appointment-two-roles','UI_APT_PHASE':phase,
             'UI_APT_DAY':desired.date().isoformat(),'UI_APT_TIME':desired.strftime('%H:%M'),'UI_APT_ID':aid}
        subprocess.run(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env=out,timeout=150,check=True)
    verify('pending',None);actual('confirm',slot);verify('confirmed',slot)
    later=slot+timedelta(days=1);actual('customer-propose',later);verify('awaiting_store',slot,later)
    actual('staff-accept',later);verify('confirmed',later)
    latest=later+timedelta(days=1);actual('staff-propose',latest);verify('awaiting_customer',later,latest)
    actual('customer-accept',latest);verify('confirmed',latest)
    actual('customer-cancel',latest)
    # An ordinary cancellation keeps its historical confirmed time if present.
    assert api('getOwnAppointment','GET',cpath,**cu)['appointment_status']=='cancelled' and api('getStaffAppointment','GET',spath,**st)['appointment_status']=='cancelled'
    assert sql('SELECT appointment_status FROM appointment WHERE appointment_id='+aid)=='cancelled' and sql('SELECT COUNT(*) FROM consumption_order WHERE appointment_id='+aid)=='0'
    print('PASS one real booking through staff confirmation, customer proposal (original time held), staff acceptance, staff proposal (original time held), customer acceptance and explicitly confirmed cancellation; both APIs/SQL checked between all phases. No unintended service order.')
if __name__=='__main__':main(scenario,client_probe=None)
