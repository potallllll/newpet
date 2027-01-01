"""04/10d workbench hub, self profile, original notice, security, and actual membership revocation."""
import os,subprocess,tempfile,time
from pathlib import Path
from datetime import datetime,timedelta,timezone
from verify_k2 import ROOT,main
from verify_faithful_desk import seed as seed_desk
from verify_m3_1_b import Shop,STORE,OWN,eventually

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql);clerk,sid=t.staff();seed_desk(base,sql)
    ctx=lambda:t.get('getSessionContext','/auth/session',actor=clerk)
    s=ctx();uid=s['platform_user_id'];v=s['staff_context']['row_version']
    dt=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=3)).replace(hour=10,minute=30,second=0,microsecond=0)
    ap=t.write('createAppointment',OWN+'/appointments','r38-hub-visit',{'appointment_type':'wash','requested_start_at':dt.isoformat(),'items':[{'pet_id':STORE,'service_item_id':STORE}]},actor=t.customer,want=201);aid=ap['appointment_id']
    msg=eventually(lambda:next((m for m in t.get('listOwnMessages','/messages?store_id=910001')['items'] if m['message_type']=='staff.appointment.create' and m['jump_target']['appointment_id']==aid),None),bool,'actual owner notice',timeout=25);mid=msg['message_id']
    def no_changes():
        assert sql('SELECT COUNT(*) FROM consumption_order WHERE appointment_id='+aid)=='0' and sql('SELECT COUNT(*) FROM consumption_order')=='3' and sql('SELECT COUNT(*) FROM payment_record')=='0' and t.get('getStaffAppointment','/staff/appointments/'+aid)['appointment_status']=='pending'
        assert sql("SELECT COUNT(*) FROM boarding_stay WHERE boarding_status='in_store'")=='2'
        assert sql("SELECT COUNT(*) FROM order_settlement WHERE is_on_hold")=='1'
    with tempfile.TemporaryDirectory(prefix='newpet-work-role-') as tmp:
        signals=Path(tmp)
        def web(mode):
            env={**os.environ,'UI_DESIGN_SCENARIO':'workbench-hub','UI_APT_PHASE':mode,'UI_HUB_AID':aid,'UI_HUB_MID':mid,'UI_HUB_SIGNALS':tmp}
            child=subprocess.Popen(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env=env)
            try:
                if mode=='revoked':
                    ends=time.monotonic()+90
                    while not (signals/'valid').exists() and child.poll() is None and time.monotonic()<ends:time.sleep(.075)
                    assert (signals/'valid').exists()
                    current=ctx()['staff_context'];t.write('removeStaff','/owner/staff/'+sid+'/remove','r38-owner-remove',{'row_version':current['row_version']})
                    assert sql('SELECT staff_status FROM staff WHERE staff_id='+sid)=='removed';(signals/'removed').touch()
                assert child.wait(timeout=135)==0
            finally:
                if child.poll() is None:child.terminate();child.wait(timeout=8)
        web('hubs');no_changes();web('profile');no_changes()
        now=ctx()['staff_context'];assert now['staff_id']==sid and now['staff_display_name']=='河畔值班员' and int(now['row_version'])==int(v)+1 and now['role_key']=='store_staff'
        assert sql('SELECT staff_display_name FROM staff WHERE staff_id='+sid)=='河畔值班员'
        assert sql('SELECT read_at IS NULL FROM in_app_message WHERE message_id='+mid)=='1';web('notice');no_changes()
        assert sql('SELECT read_at IS NOT NULL FROM in_app_message WHERE message_id='+mid)=='1'
        web('security');no_changes();web('revoked');no_changes()
    t.get('getStaffWorkbench','/staff/workbench',actor=clerk,failure=(401,'SESSION_REVOKED'))
    own=t.get('getSessionContext','/auth/session',actor=t.login('customer','join'));assert own['platform_user_id']==uid and own['staff_context'] is None
    print('PASS actual employee hub, business and quick routes, own name changed exactly once without role change; one real staff notice first validated its actual original, then marked read, reopened with no second write. Staff logout and owner removal separately revoked old credentials, same personal customer retained; booking stayed pending with no order or payment on it; the three independent prior orders stayed untouched.')
if __name__=='__main__':main(scenario,client_probe=None)
