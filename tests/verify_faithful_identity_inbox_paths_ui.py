"""Real synthetic identity handoff and inbox scope. No real OpenID/phone/WeChat or live business store."""
from pathlib import Path
from datetime import datetime,timedelta,timezone
import os,subprocess,tempfile,time
from verify_k2 import ROOT,main
from verify_m3_1_b import Shop,STORE,OWN,eventually
from verify_openid_first import api_helpers,GONE
from unified_login import exchange

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:');t=Shop(base,sql)
    when=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=2)).replace(hour=11,minute=10,second=0,microsecond=0)
    def book(n,store=STORE,kind='wash'):
        b={'appointment_type':kind,'requested_start_at':(when+timedelta(days=n)).isoformat(),'items':[{'pet_id':STORE,**({'service_item_id':STORE} if kind=='wash' else {})}]}
        if kind=='boarding':b['boarding_checkout_at']=(when+timedelta(days=n+2)).isoformat()
        return t.write('createAppointment','/customer/stores/'+store+'/appointments','r45-book-'+store+'-'+str(n),b,actor=t.customer,want=201)
    def confirm(a,who=None):return t.write('confirmAppointment','/staff/appointments/'+a['appointment_id']+'/confirm','r45-confirm-'+a['appointment_id'],{'appointment_version':a['appointment_version']},actor=who)
    other,other_staff=t.other();settings=t.get('getBusinessSettings','/owner/business-settings',actor=other_staff)
    t.write('replaceBusinessSettings','/owner/business-settings','r45-hours',{**settings,'store_business_hours':[{'weekday':i,'local_start':'08:00','local_end':'20:00'} for i in range(1,8)],'store_temporary_closures':[]},actor=other_staff,method='PUT')
    other_ap=book(2,other,'boarding');confirm(other_ap,other_staff)
    first=None
    for i in range(15):
        a=book(i);confirm(a);first=first or a
    pending=book(16)
    where=' FROM in_app_message WHERE recipient_user_id=910001 AND store_id='
    def ids(store):return sql('SELECT message_id'+where+store+' ORDER BY message_id').splitlines()
    original_ids=eventually(lambda:ids(STORE),lambda a:len(a)==31,'16 real submissions and 15 confirmations visible to this customer',timeout=60)
    assert sql("SELECT CONCAT_WS('|',SUM(message_type='appointment.create'),SUM(message_type='appointment.confirm'))"+where+STORE)=='16|15'
    remote_ids=eventually(lambda:ids(other),bool,'another store belongs to same customer but separate feed',timeout=45)
    def readflag(mid):return sql('SELECT read_at IS NOT NULL FROM in_app_message WHERE message_id='+mid)
    assert all(readflag(i)=='0' for i in [*original_ids,*remote_ids])
    def run(phase,**extra):
        return subprocess.Popen(['node',str(ROOT/'tests/verify_miniapp_design_ui.cjs'),base],cwd=ROOT,env={**os.environ,'UI_DESIGN_SCENARIO':'identity-inbox-paths','UI_APT_PHASE':phase,**extra})
    with tempfile.TemporaryDirectory(prefix='newpet-own-bulk-') as folder:
        folder=Path(folder);child=run('messages',UI_SYNC_DIR=str(folder));at=time.monotonic()
        try:
            while not (folder/'snapshot-ready').exists():
                if child.poll() is not None:raise AssertionError(('browser stopped before actual unread snapshot',child.returncode))
                if time.monotonic()-at>170:raise TimeoutError('no bulk read receipt')
                time.sleep(.08)
            confirm(pending);later=eventually(lambda:set(ids(STORE))-set(original_ids),bool,'new message after original snapshot',timeout=30)
            assert len(later)==1;(folder/'new-ready').touch()
            assert child.wait(timeout=130)==0
        finally:
            if child.poll() is None:child.terminate();child.wait(timeout=15)
    assert sql('SELECT COUNT(*)'+where+STORE+' AND read_at IS NOT NULL')=='31' and readflag(next(iter(later)))=='0'
    assert all(readflag(i)=='0' for i in remote_ids) and sql('SELECT COUNT(*) FROM in_app_message WHERE recipient_user_id<>910001 AND read_at IS NOT NULL')=='0'
    api,limited,ctx,phone,rebind=api_helpers(base)
    old=t.customer['token'];original_pets=t.get('listOwnedPets','/customer/pets',actor=t.customer)['items'];facts=sql('SELECT CONCAT_WS(\'|\',(SELECT COUNT(*) FROM appointment),(SELECT COUNT(*) FROM store_customer),(SELECT COUNT(*) FROM consumption_order),(SELECT COUNT(*) FROM payment_record))')
    assert run('cancel').wait(timeout=140)==0
    assert ctx(old)['platform_user_id']==STORE and sql("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.rebind'")=='0'
    assert t.get('getOwnAppointment',OWN+'/appointments/'+first['appointment_id'],actor=t.customer)['appointment_status']=='confirmed'
    assert run('confirm').wait(timeout=140)==0;ctx(old,**GONE)
    active=exchange(api,'conflict');assert active['context']['platform_user_id']==STORE and active['context']['staff_context'] is None
    who={'audience':'customer','token':active['access_token']}
    assert t.get('listOwnedPets','/customer/pets',actor=who)['items']==original_pets and t.get('getOwnAppointment',OWN+'/appointments/'+first['appointment_id'],actor=who)['appointment_status']=='confirmed'
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.rebind'")=='1' and facts==sql('SELECT CONCAT_WS(\'|\',(SELECT COUNT(*) FROM appointment),(SELECT COUNT(*) FROM store_customer),(SELECT COUNT(*) FROM consumption_order),(SELECT COUNT(*) FROM payment_record))')
    print('PASS real original-account rebind and scoped inbox: 31 preexisting messages read only after explicit confirmation; one concurrently emitted later message, another store and other recipients remained unread. Phone conflict/cancel-lost-204/retry untouched original, final explicit active account retained exact pets and appointment, previously issued token returned 401, one rebind audit and zero new orders or payments.')
if __name__=='__main__':main(scenario,client_probe=None)
