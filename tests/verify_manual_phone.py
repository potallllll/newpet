"""R65 disposable MySQL + Redis + Spring HTTP. WeChat provider is local, not real phone ownership."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from threading import Barrier
from verify_k2 import main,http_client
from unified_login import exchange
from verify_single_appid import VERS,FACTS

def lifecycle(base,sql):
    api=http_client(base,set())
    def wx(who):return exchange(api,who)['access_token']
    def enter(t,m,**kw):return api('enterCustomerMobile','POST','/auth/wechat/enter-phone',token=t,body={'mobile':m},**kw)
    def verify(t,code,**kw):return api('verifyEnteredCustomerMobile','POST','/auth/wechat/verify-entered-phone',token=t,body={'wx_phone_code':code},**kw)
    def ctx(t,**kw):return api('getSessionContext','GET','/auth/session',token=t,**kw)
    def business():return sql('SELECT '+','.join('(SELECT COUNT(*) FROM '+t+')' for t in ['active_staff_membership','payment_record','consumption_order','wallet_ledger']))
    start=business();gen=sql('SELECT COUNT(*) FROM platform_user')
    dup=dict(want=409,error='MOBILE_UNAVAILABLE')
    limited=wx('new');sib=wx('new')
    # Missing/wrong principal, audience, length, syntax, type and extra ownership fields.
    enter(None,'19900000003',want=401,error='AUTH_REQUIRED')
    enter(limited,'19900000003',audience='staff',want=403,error='APP_AUDIENCE_MISMATCH')
    for bad in [None,123456, '12345','１３８００００００００','19900000003 ',' 19900000003','1990000000x']:
        enter(limited,bad,want=400,error='INVALID_REQUEST')
    api('enterCustomerMobile','POST','/auth/wechat/enter-phone',token=limited,body={'mobile':'19900000003','role':'merchant_owner'},want=400,error='INVALID_REQUEST')
    enter(limited,'19900000001',**dup)
    assert sql('SELECT COUNT(*) FROM platform_user')==gen
    assert ctx(limited)['state']=='wechat_authenticated'
    # Independent store contact with the same number does not become theirs.
    sql("""INSERT INTO store_customer(store_id,customer_name,customer_contact_mobile,binding_state,created_at)
           VALUES(910001,'fixture offline contact','+8619900000003','unbound',UTC_TIMESTAMP(3));""")
    # Reserve one number for this WeChat only. The first committed response is deliberately discarded.
    enter(limited,'19900000003')
    gone=dict(want=401,error='SESSION_REVOKED')
    ctx(sib,**gone);enter(limited,'19900000003',**gone)
    me=wx('new'); c=ctx(me);uid=c['platform_user_id']
    assert c=={'platform_user_id':uid,'phone_status':'self_reported','entry_mode':'customer','staff_context':None}
    assert sql("SELECT CONCAT_WS(':',verified_mobile IS NULL,mobile_verified_at IS NULL,self_reported_mobile,mobile_claim_key) FROM platform_user WHERE platform_user_id="+uid)=='1:1:+8619900000003:+8619900000003'
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.mobile_entered' AND object_id="+uid)=='1'
    assert sql("SELECT COUNT(*) FROM wechat_binding WHERE platform_user_id="+uid)=='1'
    assert sql("SELECT COUNT(*) FROM auth_wechat_binding_group WHERE platform_user_id="+uid)=='0'
    print('PASS direct entry persisted as unverified, recovered by fresh WeChat, spent ticket and sibling rejected; audit, binding and user exactly once',flush=True)
    second=wx('conflict');enter(second,'+8619900000003',**dup)
    api('verifyWeChatPhone','POST','/auth/wechat/phone',token=second,body={'wx_phone_code':'local-new-phone'},want=409,error='ACCOUNT_BINDING_CONFLICT')
    assert ctx(second)['state']=='wechat_authenticated'
    # R69 removed the blanket phone proof requirement, not the valid invite or membership gate.
    for name,path,body in [('previewStaffInvitation','/staff-invitations/preview',{'invite_token':'x'*43}),('acceptStaffInvitation','/staff-invitations/accept',{'invite_token':'x'*43,'staff_display_name':'fixture'})]:
        api(name,'POST',path,token=me,body=body,key='r65-test-staff-deny',want=404,error='NOT_FOUND')
    api('switchSessionContext','POST','/auth/session/switch',token=me,body={'target_context':'staff'},want=403,error='ACTION_FORBIDDEN')
    # Positive R69 register and invitation flows are exercised independently in verify_r69_manual_staff.py.
    api('getStaffWorkbench','GET','/staff/workbench',audience='staff',token=me,want=403,error='APP_AUDIENCE_MISMATCH')
    assert not api('listOwnedPets','GET','/customer/pets',token=me)['items']
    assert api('getOwnWallet','GET','/customer/stores/910001/wallet',token=me)['available_balance']=='0.00'
    assert not api('getCart','GET','/customer/stores/910001/cart',token=me)['items']
    animal=api('createOwnedPet','POST','/customer/pets',token=me,key='r65-own-pet',body={'pet_name':'R65','pet_type':'cat'},want=201)
    when=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=2)).replace(hour=11,minute=5,second=0,microsecond=0)
    ap=api('createAppointment','POST','/customer/stores/910001/appointments',token=me,key='r65-own-booking',body={'appointment_type':'wash','requested_start_at':when.isoformat(),'items':[{'pet_id':animal['pet_id'],'service_item_id':'910001'}]},want=201)
    assert sql("SELECT CONCAT_WS(':',c.platform_user_id,c.customer_contact_mobile IS NULL,c.binding_state) FROM appointment a JOIN store_customer c ON c.store_id=a.store_id AND c.customer_id=a.customer_id WHERE appointment_id="+ap['appointment_id'])==uid+':1:bound'
    assert sql("SELECT COUNT(*) FROM store_customer WHERE customer_contact_mobile='+8619900000003' AND platform_user_id IS NULL AND binding_state='unbound'")=='1'
    assert start==business()
    print('PASS own pet+appointment saved independently; no phone matching, no transfer of offline assets or membership; forged invite and unauthorized switch denied server-side, no financial writes',flush=True)
    verify(me,'local-conflict-phone',want=409,error='ACCOUNT_BINDING_CONFLICT')
    assert ctx(me)==c
    upgraded=verify(me,'local-new-phone')
    assert upgraded['context']=={'platform_user_id':uid,'entry_mode':'customer','staff_context':None}
    ctx(me,**gone)
    assert sql("SELECT CONCAT_WS(':',verified_mobile,mobile_verified_at IS NOT NULL,self_reported_mobile IS NULL,mobile_claim_key) FROM platform_user WHERE platform_user_id="+uid)=='+8619900000003:1:1:+8619900000003'
    assert sql("SELECT platform_user_id FROM owner_pet WHERE owner_pet_id="+animal['pet_id'])==uid
    assert ctx(wx('new'))==upgraded['context']
    print('PASS different official number refused; genuine matching provider proof promoted same account, old sessions revoked, business IDs unchanged',flush=True)

def competition(base,sql):
    api=http_client(base,set())
    users=['join','join-2']
    r=[exchange(api,w)['access_token'] for w in users]
    barrier=Barrier(2)
    def race(i):
        barrier.wait(timeout=10)
        try:return api('enterCustomerMobile','POST','/auth/wechat/enter-phone',token=r[i],body={'mobile':('' if i==0 else '+86')+'19900000077'})
        except AssertionError as ex:
            assert ex.args[0]==('enterCustomerMobile',409,'MOBILE_UNAVAILABLE',200),ex
            return None
    with ThreadPoolExecutor(2) as pool: results=list(pool.map(race,[0,1]))
    assert sum(x is not None for x in results)==1
    owner=next(x['context']['platform_user_id'] for x in results if x)
    assert sql("SELECT COUNT(*) FROM platform_user WHERE mobile_claim_key='+8619900000077'")=='1'
    assert sql("SELECT COUNT(*) FROM wechat_binding WHERE platform_user_id="+owner)=='1'
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.mobile_entered'")=='1'
    assert sql('SELECT COUNT(*) FROM auth_miniapp_session WHERE platform_user_id='+owner)=='1'
    sql("UPDATE platform_user SET account_status='closed' WHERE platform_user_id="+owner)
    loser=r[results.index(None)]
    api('enterCustomerMobile','POST','/auth/wechat/enter-phone',token=loser,body={'mobile':'19900000077'},want=409,error='MOBILE_UNAVAILABLE')
    # Even a legacy writer using national spelling cannot insert a parallel verified account.
    try:sql("INSERT INTO platform_user(verified_mobile,mobile_verified_at,created_at) VALUES('19900000077',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))")
    except Exception as ex:assert 'uq_platform_mobile_claim' in str(ex),type(ex)
    else:raise AssertionError('duplicate verified row bypassed DB invariant')
    print('PASS parallel two-OpenID canonical duplicate: one 200 and one 409; one user+binding+session+audit. Closed number remains reserved.',flush=True)

def upgrade(base,sql,restart):
    assert sql(VERS)=='001,002,003,004,005'
    original=sql(FACTS)
    old=sql("SELECT CONCAT_WS(':',version,checksum) FROM flyway_schema_history WHERE success ORDER BY installed_rank")
    # V005 permits a national version of a pre-existing canonical global account number.
    # V006 must halt instead of coalescing, deleting, or silently assigning either account.
    sql("INSERT INTO platform_user(verified_mobile,mobile_verified_at,created_at) VALUES('19900000001',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))")
    # Preflight detects collision without exposing personal numbers.
    conflicts=sql("""SELECT COUNT(*) FROM (SELECT CASE WHEN CHAR_LENGTH(verified_mobile)=11 AND LEFT(verified_mobile,1)='1' THEN CONCAT('+86',verified_mobile) ELSE verified_mobile END k FROM platform_user GROUP BY k HAVING COUNT(*)>1) v""")
    assert conflicts=='1'
    # Run the exact DDL on a separate clone of the conflicting fixture, not via Flyway repair.
    snapshot_with_collision=sql.snapshot().decode()
    sql("CREATE DATABASE r65_duplicate; USE r65_duplicate;\n"+snapshot_with_collision,admin=True)
    ddl=(Path(__file__).resolve().parents[1]/'backend/src/main/resources/db/migration/V006__customer_self_reported_mobile.sql').read_text()
    try:sql("USE r65_duplicate;\n"+ddl,admin=True)
    except Exception as ex:assert 'Duplicate entry' in str(ex) and 'uq_platform_mobile_claim' in str(ex),type(ex)
    else:raise AssertionError('canonical collision must refuse migration')
    assert sql("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='r65_duplicate' AND table_name='platform_user' AND column_name='self_reported_mobile'",admin=True)=='0'
    print('PASS colliding populated V005 clone: exact V006 DDL rejected, no partial schema alteration.',flush=True)

    # Remove ONLY the artificial collision we just seeded in this disposable V005 DB.
    sql("DELETE FROM platform_user WHERE verified_mobile='19900000001'")
    backup=sql.snapshot().decode()
    restart(overrides={'SPRING_FLYWAY_TARGET':'6'})
    assert sql(VERS)=='001,002,003,004,005,006' and sql(FACTS)==original
    assert sql("SELECT CONCAT_WS(':',version,checksum) FROM flyway_schema_history WHERE success AND installed_rank<=5 ORDER BY installed_rank")==old
    assert sql("SELECT COUNT(*) FROM platform_user WHERE self_reported_mobile IS NOT NULL OR verified_mobile IS NULL OR mobile_verified_at IS NULL")=='0'
    sql("CREATE DATABASE r65_restore; USE r65_restore;\n"+backup,admin=True)
    assert sql('USE r65_restore;'+FACTS,admin=True)==original
    assert sql('USE r65_restore;'+VERS,admin=True)=='001,002,003,004,005'
    print('PASS seeded V005 canonical-duplicate preflight -> V006; history/audit/assets/user bindings unchanged. Pre-upgrade snapshot restored in separate fresh fixture DB.',flush=True)

def limit(base,sql):
    api=http_client(base,set()); n=sql('SELECT COUNT(*) FROM platform_user')
    for i in range(6):
        # A fresh wx.login and a new restricted bearer cannot reset identity quota.
        ticket=exchange(api,'new')['access_token']
        expected=dict(want=409,error='MOBILE_UNAVAILABLE') if i<5 else dict(want=429,error='TOO_MANY_REQUESTS')
        api('enterCustomerMobile','POST','/auth/wechat/enter-phone',body={'mobile':'19900000001'},token=ticket,**expected)
    assert sql('SELECT COUNT(*) FROM platform_user')==n
    print('PASS fifth duplicate then sixth attempt 429 across six wx.login sessions; no user created.',flush=True)

if __name__=='__main__':
    main(upgrade,None,server_control=True,server_env={'SPRING_FLYWAY_TARGET':'5'})
    main(lifecycle,None);main(competition,None);main(limit,None)
