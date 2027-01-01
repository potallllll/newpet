"""R69: disposable real Spring/MySQL/Redis, synthetic WeChat provider only."""
from verify_k2 import main,http_client
from unified_login import exchange

def scenario(base,sql):
    assert base.startswith('http://127.0.0.1:')
    api=http_client(base,set())
    def wx(name): return exchange(api,name)['access_token']
    def enter(token,number): return api('enterCustomerMobile','POST','/auth/wechat/enter-phone',token=token,body={'mobile':number})
    def ctx(token,aud='customer',**kw): return api('getSessionContext','GET','/auth/session',token=token,audience=aud,**kw)
    def switch(token):return api('switchSessionContext','POST','/auth/session/switch',token=token,body={'target_context':'staff'})
    initial=sql('SELECT '+','.join('(SELECT COUNT(*) FROM '+t+')' for t in ['payment_record','wallet_ledger','consumption_order']))
    owner_limited=wx('new')
    api('registerOwnerStore','POST','/owner/store',token=owner_limited,body={'store_name':'fixture','store_address':'fixture'},key='r69-limited-owner',want=403,error='PHONE_BINDING_REQUIRED')
    owner=enter(owner_limited,'19900000003');ou=owner['context']['platform_user_id'];ot=owner['access_token']
    assert owner['context']['entry_mode']=='customer' and owner['context']['staff_context'] is None
    api('switchSessionContext','POST','/auth/session/switch',token=ot,body={'target_context':'staff'},want=403,error='ACTION_FORBIDDEN')
    api('getStaffWorkbench','GET','/staff/workbench',audience='staff',token=ot,want=403,error='APP_AUDIENCE_MISMATCH')
    shop=api('registerOwnerStore','POST','/owner/store',token=ot,body={'store_name':'R69隔离测试门店','store_address':'合成地址，非营业'},key='r69-owner-create',want=201)
    sid=shop['store_id'];assert shop['role_key']=='merchant_owner' and sid!='910001'
    assert sql(f"SELECT COUNT(*) FROM active_staff_membership WHERE platform_user_id={ou} AND store_id={sid} AND staff_role='merchant_owner'")=='1'
    assert sql(f"SELECT (verified_mobile IS NULL AND mobile_verified_at IS NULL AND self_reported_mobile IS NOT NULL) FROM platform_user WHERE platform_user_id={ou}")=='1'
    assert ctx(ot)['staff_context']['store_id']==sid and ctx(ot)['phone_status']=='self_reported'
    owner_staff=switch(ot);os=owner_staff['access_token'];assert owner_staff['context']['staff_context']['role_key']=='merchant_owner'
    ctx(ot,want=401,error='SESSION_REVOKED');api('getStaffWorkbench','GET','/staff/workbench',audience='staff',token=os)
    inv=api('createStaffInvitation','POST','/owner/staff-invitations',audience='staff',token=os,key='r69-owner-invite',want=201)
    assert inv['invite_token']
    emp_limited=wx('join');emp=enter(emp_limited,'19900000007');eu=emp['context']['platform_user_id'];et=emp['access_token']
    assert eu!=ou and emp['context']['staff_context'] is None
    api('previewStaffInvitation','POST','/staff-invitations/preview',token=et,body={'invite_token':'x'*43},want=404,error='NOT_FOUND')
    preview=api('previewStaffInvitation','POST','/staff-invitations/preview',token=et,body={'invite_token':inv['invite_token']})
    assert preview['store_id']==sid and preview['verified_mobile'] is None and preview['contact_mobile']=='+8619900000007' and preview['phone_status']=='self_reported'
    assert ctx(et)['staff_context'] is None # preview cannot grant a role
    member=api('acceptStaffInvitation','POST','/staff-invitations/accept',token=et,key='r69-employee-accept',body={'invite_token':inv['invite_token'],'staff_display_name':'隔离员工'})
    assert member['store_id']==sid and member['role_key']=='store_staff'
    assert ctx(et)['staff_context']['staff_id']==member['staff_id']
    staff=switch(et);st=staff['access_token'];assert staff['context']['phone_status']=='self_reported'
    api('getStaffWorkbench','GET','/staff/workbench',audience='staff',token=st)
    api('listStoreStaff','GET','/owner/staff',audience='staff',token=st,want=403,error='ACTION_FORBIDDEN')
    rows=api('listStoreStaff','GET','/owner/staff',audience='staff',token=os)['items']
    own=next(row for row in rows if row['staff_id']==member['staff_id']);assert own['verified_mobile'] is None and own['contact_mobile']=='+8619900000007' and own['phone_status']=='self_reported'
    another=wx('join-2');api('enterCustomerMobile','POST','/auth/wechat/enter-phone',token=another,body={'mobile':'19900000007'},want=409,error='MOBILE_UNAVAILABLE')
    assert sql(f"SELECT COUNT(*) FROM active_staff_membership WHERE platform_user_id IN ({ou},{eu})")=='2'
    assert sql(f"SELECT COUNT(*) FROM platform_user WHERE platform_user_id IN ({ou},{eu}) AND verified_mobile IS NULL AND mobile_verified_at IS NULL")=='2'
    # The existing owner session is the only authority for employee removal.
    api('removeStaff','POST',f"/owner/staff/{member['staff_id']}/remove",audience='staff',token=os,key='r69-revoke-employee',body={'row_version':own['row_version']})
    ctx(st,'staff',want=401,error='SESSION_REVOKED')
    assert sql(f"SELECT COUNT(*) FROM active_staff_membership WHERE platform_user_id={eu}")=='0'
    # A new invitation intentionally rehires the same platform/staff identity; the spent invitation cannot.
    emp_again=wx('join')
    api('previewStaffInvitation','POST','/staff-invitations/preview',token=emp_again,body={'invite_token':inv['invite_token']},want=409,error="STATE_CONFLICT")
    rehire=api('createStaffInvitation','POST','/owner/staff-invitations',audience='staff',token=os,key='r69-rehire-invite',want=201)
    prev=api('previewStaffInvitation','POST','/staff-invitations/preview',token=emp_again,body={'invite_token':rehire['invite_token']})
    assert prev['staff_display_name']=='隔离员工' and prev['phone_status']=='self_reported'
    reinstated=api('acceptStaffInvitation','POST','/staff-invitations/accept',token=emp_again,key='r69-rehire-accept',body={'invite_token':rehire['invite_token'],'staff_display_name':'隔离员工返聘'})
    assert reinstated['staff_id']==member['staff_id'] and reinstated['store_id']==sid
    newstaff=switch(emp_again)['access_token'];api('getStaffWorkbench','GET','/staff/workbench',audience='staff',token=newstaff)
    ctx(st,'staff',want=401,error='SESSION_REVOKED')
    owner_customer=wx('new')
    proof=api('verifyEnteredCustomerMobile','POST','/auth/wechat/verify-entered-phone',token=owner_customer,body={'wx_phone_code':'local-new-phone'})
    assert proof['context']['platform_user_id']==ou and proof['context']['staff_context']['store_id']==sid and 'phone_status' not in proof['context']
    ctx(os,'staff',want=401,error='SESSION_REVOKED')
    owner_fresh=switch(proof['access_token'])['access_token']
    api('getStaffWorkbench','GET','/staff/workbench',audience='staff',token=owner_fresh)
    assert sql(f"SELECT COUNT(*) FROM active_staff_membership WHERE platform_user_id IN ({ou},{eu}) AND store_id={sid}")=='2'
    assert initial==sql('SELECT '+','.join('(SELECT COUNT(*) FROM '+t+')' for t in ['payment_record','wallet_ledger','consumption_order']))
    print('PASS registered unverified owner/new store and valid invite, explicit accept, correct unverified contact projection, active context only, wrong-role rejection, duplicate phone rejection, removal revokes session, valid rehire preserves staff ID, same-owner verification preserves membership and revokes old tickets, no financial writes')
if __name__=='__main__': main(scenario,None)
