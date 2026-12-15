"""M2.1 executable HTTP acceptance against an isolated MySQL/Redis/JAR stack."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from threading import Barrier
from urllib.parse import quote

from verify_k2 import http_client, main

CHINA=timezone(timedelta(hours=8))


def exercise(base,sql):
    seen=set()
    sql("UPDATE store_pet SET store_pet_id=920001 WHERE store_id=910001 AND store_pet_id=910001")
    call=http_client(base,seen)
    def api(op,method,path,**kwargs):
        def trace(headers):
            print(f"{method} {op} {kwargs.get('want',200)} request={headers['X-Request-ID']}",flush=True)
        return call(op,method,path,inspect_headers=trace,**kwargs)
    def exchange(role,code):
        return api("exchangeWeChat","POST","/auth/wechat/exchange",audience=role,body={"wx_login_code":"local-"+code})
    def login(role,code,phone=None):
        result=exchange(role,code)
        if result["state"]=="mobile_required":
            result=api("verifyWeChatPhone","POST","/auth/wechat/phone",audience=role,token=result["challenge_token"],
                       body={"wx_phone_code":"local-"+phone+"-phone"})
        return {"audience":role,"token":result["access_token"]}
    owner=login("staff","owner")
    customer=login("customer","customer")
    member=login("staff","join","join")
    founder=login("staff","founder","founder")
    owner_context=api("getSessionContext","GET","/auth/session",**owner)["staff_context"]
    assert exchange("staff","owner")["context"]["staff_context"]==owner_context
    store_id=owner_context["store_id"]
    appt_path=f"/customer/stores/{store_id}/appointments"

    def post(op,path,actor,key,body=None,**kwargs):
        return api(op,"POST",path,**actor,key="m21-"+key,body=body,**kwargs)
    def read(op,path,actor,**kwargs):
        return api(op,"GET",path,**actor,**kwargs)

    founded=post("registerOwnerStore","/owner/store",founder,"found",{"store_name":"M2社区店","store_address":"合成地址"},want=201)
    assert founded["staff_display_name"]=="老板" and founded["row_version"]=="1"
    assert sql(f"SELECT store_profile_activated_at IS NULL FROM store WHERE store_id={founded['store_id']}")=="1"
    assert founded==post("registerOwnerStore","/owner/store",founder,"found",{"store_name":"M2社区店","store_address":"合成地址"},want=201)
    founder=login("staff","founder","founder")
    assert read("getBusinessSettings","/owner/business-settings",founder)["store_business_hours"]==[]
    assert founded["store_id"] in [row["store_id"] for row in read("listPublicStores","/stores",{})["items"]]
    one=post("createStaffInvitation","/owner/staff-invitations",owner,"invite",want=201)
    assert post("createStaffInvitation","/owner/staff-invitations",owner,"invite",want=201)==one
    token=one["invite_token"]
    preview=post("previewStaffInvitation","/staff-invitations/preview",member,"preview",{"invite_token":token})
    assert preview["store_id"]==store_id and preview["verified_mobile"].endswith("0004")
    assert sql(f"SELECT TIMESTAMPDIFF(HOUR,created_at,staff_invitation_expires_at) FROM staff_invitation WHERE staff_invitation_id={one['staff_invitation_id']}")=="12"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='staff_invite.create' AND JSON_CONTAINS_PATH(new_state,'one','$.invite_token')")=="0"
    assert sql("SELECT COUNT(*) FROM invite_replay_secret")=="1"

    # Two concurrent submissions from one account must also consume the invite only once.
    body={"invite_token":token,"staff_display_name":" 小方 "}
    invites="/staff-invitations/accept"
    def accept(index):
        try:
            return post("acceptStaffInvitation",invites,member,"join-"+str(index),body)
        except AssertionError as error:
            assert error.args[0]==("acceptStaffInvitation",409,"STATE_CONFLICT",200),error
            return None
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(accept,range(2)))
    assert sum(x is not None for x in results)==1
    won=next(x for x in results if x)
    assert post("acceptStaffInvitation",invites,member,"join-"+str(results.index(won)),body)==won
    staff_id=won["staff_id"]
    assert sql("SELECT COUNT(*) FROM invite_replay_secret")=="0"
    member=login("staff","join","join")
    read("listStoreStaff","/owner/staff",member,want=403,error="ACTION_FORBIDDEN")
    team=read("listStoreStaff","/owner/staff",owner)["items"]
    assert any(r["staff_id"]==staff_id and r["staff_display_name"]=="小方" for r in team)
    own=read("getSessionContext","/auth/session",member)["staff_context"]
    nochange_body={"row_version":own["row_version"],"staff_display_name":own["staff_display_name"]}
    nochange=api("changeOwnDisplayName","PATCH","/staff/me/display-name",**member,key="m21-nochange",body=nochange_body)
    assert nochange["row_version"]==own["row_version"]
    api("changeOwnDisplayName","PATCH","/staff/me/display-name",**member,key="m21-nochange",
        body={**nochange_body,"staff_display_name":"同键不同称呼"},want=409,error="IDEMPOTENCY_CONFLICT")
    name=api("changeOwnDisplayName","PATCH","/staff/me/display-name",**member,key="m21-name",
             body={"row_version":own["row_version"],"staff_display_name":"小方店员","audit_reason":None})
    assert api("changeOwnDisplayName","PATCH","/staff/me/display-name",**member,key="m21-nochange",
        body={**nochange_body,"audit_reason":"   "})==nochange
    api("changeOwnDisplayName","PATCH","/staff/me/display-name",**member,key="m21-name",
        body={"row_version":name["row_version"],"staff_display_name":"小方店员"},want=409,error="IDEMPOTENCY_CONFLICT")
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='staff.own_name'")=="1"
    route="/owner/staff/"+staff_id
    disabled=post("disableStaff",route+"/disable",owner,"disable",{"row_version":name["row_version"]})
    read("getStaffWorkbench","/staff/workbench",member,want=401,error="SESSION_REVOKED")
    fresh_invite=post("createStaffInvitation","/owner/staff-invitations",owner,"invite-other",want=201)
    disabled_login=login("staff","join","join")
    post("acceptStaffInvitation",invites,disabled_login,"disabled-join",
         {"invite_token":fresh_invite["invite_token"],"staff_display_name":"不能跳过恢复"},want=409,error="INVITE_INELIGIBLE")
    restored=post("restoreStaff",route+"/restore",owner,"restore",{"row_version":disabled["row_version"]})
    read("getStaffWorkbench","/staff/workbench",member,want=401,error="SESSION_REVOKED")
    removed=post("removeStaff",route+"/remove",owner,"remove",{"row_version":restored["row_version"]})
    assert removed["staff_status"]=="removed" and all(r["staff_id"]!=staff_id for r in read("listStoreStaff","/owner/staff",owner)["items"])
    rehire_preview=api("previewStaffInvitation","POST","/staff-invitations/preview",**disabled_login,
                       body={"invite_token":fresh_invite["invite_token"]})
    assert rehire_preview["staff_display_name"]=="小方店员"
    unrelated=login("staff","join-2","join-2")
    other_preview=api("previewStaffInvitation","POST","/staff-invitations/preview",**unrelated,
                      body={"invite_token":fresh_invite["invite_token"]})
    assert "staff_display_name" not in other_preview
    rehire_body={"invite_token":fresh_invite["invite_token"],"staff_display_name":"重返门店"}
    rehire_ready=Barrier(2)
    def confirm_rehire():
        rehire_ready.wait(timeout=10)
        return post("acceptStaffInvitation",invites,disabled_login,"rejoin",rehire_body)
    def preview_during_rehire():
        rehire_ready.wait(timeout=10)
        try:
            return api("previewStaffInvitation","POST","/staff-invitations/preview",**disabled_login,
                       body={"invite_token":fresh_invite["invite_token"]})
        except AssertionError as error:
            assert error.args[0]==("previewStaffInvitation",409,"STATE_CONFLICT",200),error
            return None
    with ThreadPoolExecutor(2) as pool:
        joining=pool.submit(confirm_rehire)
        previewing=pool.submit(preview_during_rehire)
        rejoined=joining.result()
        concurrent_preview=previewing.result()
    assert rejoined["staff_id"]==staff_id
    if concurrent_preview is not None:
        assert concurrent_preview["staff_display_name"]=="小方店员"
    assert post("acceptStaffInvitation",invites,disabled_login,"rejoin",rehire_body)==rejoined
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='staff_invite.accept'"
               f" AND object_id='{fresh_invite['staff_invitation_id']}'")=="1"
    member=login("staff","join","join")
    assert read("getStaffWorkbench","/staff/workbench",member)["business_date"]
    expiring=post("createStaffInvitation","/owner/staff-invitations",owner,"expiring",want=201)
    sql(f"""UPDATE staff_invitation SET created_at=UTC_TIMESTAMP(3)-INTERVAL 12 HOUR,
        staff_invitation_expires_at=UTC_TIMESTAMP(3) WHERE staff_invitation_id={expiring['staff_invitation_id']}""")
    post("previewStaffInvitation","/staff-invitations/preview",member,"expired-preview",
         {"invite_token":expiring["invite_token"]},want=409,error="STATE_CONFLICT")
    print("PASS invite seal and replay, 12-hour expiry, races, revocation, restoration and same-ID rehire",flush=True)

    schedule=read("getBusinessSettings","/owner/business-settings",owner)
    public=read("getPublicBusinessHours",f"/stores/{store_id}/business-hours",{})
    assert schedule["store_business_hours"]==public["store_business_hours"]
    service_body={"business_item_category":"other","service_item_name":"剪趾甲","reference_price":"15.00"}
    post("createServiceItem","/owner/service-items",owner,"new-service-null",
         {**service_body,"service_item_description":None},want=400,error="INVALID_REQUEST")
    service=post("createServiceItem","/owner/service-items",owner,"new-service",service_body,want=201)
    item="/owner/service-items/"+service["service_item_id"]
    assert read("listStoreServiceItems","/staff/service-items?business_item_category=other",member)["items"]==[service]
    updated=api("updateServiceItem","PUT",item,**owner,key="m21-edit-service",
        body={**service_body,"reference_price":"16.00","service_item_version":service["service_item_version"]})
    stopped=post("disableServiceItem",item+"/disable",owner,"disable-item",{"service_item_version":updated["service_item_version"]})
    assert stopped["service_item_enabled"] is False
    revived=post("restoreServiceItem",item+"/restore",owner,"restore-item",{"service_item_version":stopped["service_item_version"]})
    assert revived["service_item_enabled"] is True and revived["reference_price"]=="16.00"
    read("listStoreServiceItems","/staff/service-items?business_item_category=bad",member,want=400,error="INVALID_REQUEST")

    local=post("createLocalCustomer","/staff/customers",member,"create-local",{"customer_name":"本地熟客","customer_contact_wechat":"localfixture"},want=201)
    cpath="/staff/customers/"+local["customer_id"]
    localpet=post("createLocalPet",cpath+"/pets",member,"create-local-pet",{"pet_name":"附近的小猫","pet_type":"cat","pet_breed":"不详"},want=201)
    assert read("getLocalCustomer",cpath,member)["pets"]==[localpet]
    assert read("listStoreCustomers","/staff/customers?query="+quote("附近的小猫"),member)["items"][0]["customer_id"]==local["customer_id"]
    assert read("listStoreCustomers","/staff/customers",member)["items"]
    assert read("listStoreCustomers","/staff/customers?query="+"x"*128,member)["items"]==[]
    for invalid_query in ("", "x"*129):
        read("listStoreCustomers","/staff/customers?query="+invalid_query,member,
             want=400,error="INVALID_REQUEST")
    read("getLocalCustomer",cpath,founder,want=404,error="NOT_FOUND")
    post("createLocalCustomer","/staff/customers",member,"duplicate-mobile",
         {"customer_name":"相同手机号","customer_contact_mobile":"19900000001"},want=409,error="CUSTOMER_LINK_REQUIRED")

    slot=(datetime.now(CHINA)+timedelta(days=3)).replace(hour=10,minute=13,second=0,microsecond=0)
    booking={"appointment_type":"wash","requested_start_at":slot.isoformat(),"items":[{"pet_id":"910001","service_item_id":"910001"}]}
    def book(tag,body=booking): return post("createAppointment",appt_path,customer,tag,body,want=201)
    def staff_path(row): return "/staff/appointments/"+row["appointment_id"]
    def own_path(row): return f"/customer/stores/{row['store_id']}/appointments/{row['appointment_id']}"
    def confirm(row,tag,actor=owner):
        return post("confirmAppointment",staff_path(row)+"/confirm",actor,tag,{"appointment_version":row["appointment_version"]})
    def propose(row,actor,tag,start,**kw):
        is_staff=actor["audience"]=="staff"
        path=(staff_path(row) if is_staff else own_path(row))+"/reschedule-proposals"
        return post("proposeStaffReschedule" if is_staff else "proposeCustomerReschedule",path,actor,tag,
                    {"appointment_version":row["appointment_version"],"requested_start_at":start.isoformat(),**kw.pop("fields",{})},**{"want":201,**kw})
    def decide(row,actor,tag,decision,**kw):
        is_staff=actor["audience"]=="staff"
        path=(staff_path(row) if is_staff else own_path(row))+"/reschedule-proposals/"+row["active_proposal"]["reschedule_proposal_id"]+"/decide"
        return post("decideStaffReschedule" if is_staff else "decideCustomerReschedule",path,actor,tag,
            {"appointment_version":row["appointment_version"],"decision":decision},**kw)

    open_app=book("booking")
    initial=read("getStaffAppointment",staff_path(open_app),owner)
    local_id=initial["items"][0]["pet_id"]
    assert local_id!="910001"
    old_pet_name=initial["items"][0]["pet_name"]
    ownpet=api("editOwnedPet","PATCH","/customer/pets/910001",**customer,key="m21-edit-pet",
               body={"row_version":"1","pet_name":"本人宠物","pet_breed":None})
    assert ownpet["pet_name"]=="本人宠物" and ownpet["pet_breed"] is None
    assert read("getStaffAppointment",staff_path(open_app),owner)["items"][0]["pet_name"]==old_pet_name
    pending_offer=book("pending-staff-offer")
    latest_pet_view=read("getStaffAppointment",staff_path(pending_offer),owner)["items"][0]
    assert latest_pet_view["pet_name"]=="本人宠物" and latest_pet_view["pet_breed"]==initial["items"][0]["pet_breed"]
    staff_changed=propose(pending_offer,owner,"pending-owner-offer",slot+timedelta(minutes=15),
                          fields={"items":[{"pet_id":local_id,"service_item_id":"910001"}]})
    assert staff_changed["active_proposal"]["items"][0]["pet_id"]==local_id
    view=read("listStaffAppointments","/staff/appointments?view=pending",owner)
    assert any(row["appointment_id"]==pending_offer["appointment_id"] and row["appointment_status"]=="awaiting_customer"
               for row in view["items"])
    assert not any(row["resource_id"]==pending_offer["appointment_id"] for row in
                   read("getStaffWorkbench","/staff/workbench",owner)["pending_appointment"])
    decide(staff_changed,owner,"withdraw-pending-offer","withdraw")
    assert any(x["resource_id"]==open_app["appointment_id"] for x in read("getStaffWorkbench","/staff/workbench",owner)["pending_appointment"])
    replacement=slot+timedelta(minutes=30)
    propose(open_app,customer,"no-store-text",replacement,
            fields={"store_response_reason":"\u3000不能代门店填写 "},want=400,error="INVALID_REQUEST")
    pending=propose(open_app,customer,"replace-pending",replacement)
    assert pending["active_proposal"] is None and pending["appointment_status"]=="pending"
    for blank in (None,""," \t\r\n","\u3000","\ufeff\u00a0\u0085"):
        assert propose(open_app,customer,"replace-pending",replacement,
                       fields={"store_response_reason":blank})==pending
    propose(open_app,customer,"replace-pending",replacement,
            fields={"store_response_reason":"仍不能代门店填写"},want=400,error="INVALID_REQUEST")
    assert sql(f"""SELECT COUNT(*),COUNT(audit_reason) FROM audit_log
        WHERE action_key='appointment.propose' AND object_id='{int(open_app["appointment_id"])}'""").split()==["1","0"]
    assert read("getStaffAppointment",staff_path(pending),owner)["items"][0]["pet_name"]=="本人宠物"
    confirmed=confirm(pending,"confirm")
    actual=confirmed["confirmed_start_at"]
    target=slot+timedelta(hours=2)
    proposal=propose(confirmed,customer,"customer-change",target,fields={"store_response_reason":" \u00a0"})
    assert proposal["active_proposal"]["store_response_reason"] is None
    assert propose(confirmed,customer,"customer-change",target)==proposal
    assert proposal["confirmed_start_at"]==actual and proposal["appointment_status"]=="awaiting_store"
    update=decide(proposal,owner,"staff-accept","accept")
    assert update["appointment_status"]=="confirmed" and update["confirmed_start_at"]!=actual
    assert decide(proposal,owner,"staff-accept","accept")==update
    staff_offer=propose(update,owner,"staff-changes",target+timedelta(hours=2),fields={"store_response_reason":"改到下午"})
    assert staff_offer["active_proposal"]["store_response_reason"]=="改到下午"
    assert read("getOwnAppointment",own_path(update),customer)["active_proposal"]["store_response_reason"]=="改到下午"
    decide(staff_offer,owner,"wrong-side","accept",want=403,error="ACTION_FORBIDDEN")
    closure={"starts_at":(target+timedelta(hours=1,minutes=55)).isoformat(),"ends_at":(target+timedelta(hours=3)).isoformat()}
    current_closure={"starts_at":(target-timedelta(minutes=2)).isoformat(),"ends_at":(target+timedelta(minutes=2)).isoformat()}
    replacement={**schedule,"store_temporary_closures":[closure,current_closure]}
    latest=api("replaceBusinessSettings","PUT","/owner/business-settings",**owner,key="m21-hours",body=replacement)
    assert latest["store_business_settings_version"]!=schedule["store_business_settings_version"]
    assert any(x["resource_id"]==update["appointment_id"] for x in read("getStaffWorkbench","/staff/workbench",owner)["exception_and_due"])
    decide(staff_offer,customer,"closed-slot","accept",want=422,error="STORE_NOT_OPEN")
    user_reject=decide(staff_offer,customer,"reject-date","reject")
    assert user_reject["confirmed_start_at"]==update["confirmed_start_at"]
    assert read("getOwnAppointment",own_path(user_reject),customer)["active_proposal"] is None
    event_count=lambda: sql(f"SELECT COUNT(*) FROM outbox_event WHERE event_type='appointment.business_hours_changed' AND subject_id='{update['appointment_id']}'")
    prior_events=event_count()
    other_closure={"starts_at":(target+timedelta(days=1)).isoformat(),
                   "ends_at":(target+timedelta(days=1,hours=1)).isoformat()}
    latest=api("replaceBusinessSettings","PUT","/owner/business-settings",**owner,key="m21-hours-other",
               body={**latest,"store_temporary_closures":[closure,current_closure,other_closure]})
    assert event_count()==prior_events
    moved=propose(user_reject,owner,"move-to-open",slot+timedelta(minutes=45))
    user_reject=decide(moved,customer,"accept-open","accept")
    assert not any(row["resource_id"]==update["appointment_id"] for row in
                   read("getStaffWorkbench","/staff/workbench",owner)["exception_and_due"])
    api("replaceBusinessSettings","PUT","/owner/business-settings",**owner,key="m21-hours-open",
        body={**latest,"store_temporary_closures":[]})
    hint=api("matchQuickOrderAppointment","POST","/staff/appointments/match",**owner,
             body={"customer_id":"910001","pet_ids":[local_id],"arrival_at":target.isoformat()})
    assert hint["match_token"] and any(r["appointment_id"]==update["appointment_id"] for r in hint["items"])
    assert next(r for r in hint["items"] if r["appointment_id"]==update["appointment_id"])["items"][0]["pet_id"]==local_id
    page=read("listOwnAppointments",appt_path+"?limit=1",customer)
    assert page["items"][0]["appointment_id"]==pending_offer["appointment_id"]

    boundary=confirm(book("boundary"),"confirm-boundary")
    sql(f"UPDATE appointment SET confirmed_start_at=UTC_TIMESTAMP(3)+INTERVAL 6 HOUR WHERE appointment_id={boundary['appointment_id']}")
    propose(boundary,customer,"six-hours",slot,want=422,error="TIME_WINDOW_CLOSED")
    cancelled=post("cancelCustomerAppointment",own_path(boundary)+"/cancel",customer,"cancel-inside-six",
                   {"appointment_version":boundary["appointment_version"]})
    for optional in (None,"","   "):
        assert post("cancelCustomerAppointment",own_path(boundary)+"/cancel",customer,"cancel-inside-six",
                    {"appointment_version":boundary["appointment_version"],"audit_reason":optional})==cancelled
    assert cancelled["appointment_status"]=="cancelled"
    no_show=confirm(book("no-show"),"confirm-no-show")
    post("markAppointmentNoShow",staff_path(no_show)+"/mark-no-show",owner,"too-early",{"appointment_version":"2"},want=409,error="STATE_CONFLICT")
    sql(f"UPDATE appointment SET confirmed_start_at=UTC_TIMESTAMP(3)-INTERVAL 1 SECOND WHERE appointment_id={no_show['appointment_id']}")
    assert read("getOwnAppointment",own_path(no_show),customer)["appointment_status"]=="confirmed"
    missed=post("markAppointmentNoShow",staff_path(no_show)+"/mark-no-show",owner,"mark-no-show",
                {"appointment_version":"2","audit_reason":" 已电话核实 "})
    assert missed["appointment_cancel_reason"]=="no_show" and missed["appointment_status"]=="cancelled"
    assert sql("SELECT HEX(audit_reason) FROM audit_log WHERE action_key='appointment.mark_no_show'")=="已电话核实".encode().hex().upper()
    rejected=book("rejected")
    decline=post("rejectAppointment",staff_path(rejected)+"/reject",owner,"reject",
                 {"appointment_version":"1","store_response_reason":"临时无法接待"})
    assert decline["appointment_status"]=="rejected"
    assert read("getOwnAppointment",own_path(rejected),customer)["store_response_reason"]=="临时无法接待"
    ended=post("cancelStaffAppointment",staff_path(update)+"/cancel",owner,"staff-cancel",
               {"appointment_version":user_reject["appointment_version"],"audit_reason":None})
    assert ended["appointment_status"]=="cancelled"
    cancel_visit=confirm(book("cancel-linked"),"confirm-cancel-linked")
    cancel_order=post("convertAppointment",staff_path(cancel_visit)+"/convert",owner,"convert-for-cancel",
                      {"appointment_version":cancel_visit["appointment_version"]},want=201)["order"]["order_id"]
    cancel_now=read("getStaffAppointment",staff_path(cancel_visit),owner)
    sql(f"""INSERT INTO coupon_template(store_id,coupon_name,terms_json) VALUES(910001,'fixture',JSON_OBJECT());
    INSERT INTO coupon_instance(store_id,customer_id,coupon_template_id,coupon_source_type,entitlement_kind,
      terms_snapshot,valid_from,valid_until)
    VALUES(910001,910001,LAST_INSERT_ID(),'manual_grant','coupon',JSON_OBJECT(),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 1 DAY);
    INSERT INTO coupon_settlement_lock(store_id,coupon_instance_id,customer_id,entitlement_kind,order_id,
      settlement_id,lock_token,locked_at,lock_expires_at)
    SELECT store_id,LAST_INSERT_ID(),910001,'coupon',order_id,settlement_id,RANDOM_BYTES(16),UTC_TIMESTAMP(3),
      UTC_TIMESTAMP(3)+INTERVAL 10 MINUTE FROM order_settlement WHERE store_id=910001 AND order_id={cancel_order}""")
    request_body={"appointment_version":cancel_now["appointment_version"]}
    post("cancelStaffAppointment",staff_path(cancel_visit)+"/cancel",owner,"locked-cancel",
         request_body,want=409,error="STATE_CONFLICT")
    assert sql(f"SELECT order_status FROM consumption_order WHERE order_id={cancel_order}")=="open"
    sql(f"DELETE FROM coupon_settlement_lock WHERE store_id=910001 AND order_id={cancel_order}")
    assert post("cancelStaffAppointment",staff_path(cancel_visit)+"/cancel",owner,"unlocked-cancel",
                request_body)["appointment_status"]=="cancelled"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='appointment.cancel_linked'")=="3"
    assert sql(f"SELECT order_status FROM consumption_order WHERE order_id={cancel_order}")=="cancelled"
    old=confirm(book("converted-offer"),"confirm-converted")
    pending_change=propose(old,customer,"before-conversion",slot+timedelta(hours=1),
                           fields={"items":[{"pet_id":"910001","service_item_id":"910002"}]})
    original_order=post("convertAppointment",staff_path(old)+"/convert",owner,"early-conversion",
                        {"appointment_version":pending_change["appointment_version"]},want=201)
    converted_hint=api("matchQuickOrderAppointment","POST","/staff/appointments/match",**owner,
                       body={"customer_id":"910001","pet_ids":[local_id],"arrival_at":slot.isoformat()})
    assert any(row["appointment_id"]==old["appointment_id"] for row in converted_hint["items"])
    fresh=read("getStaffAppointment",staff_path(old),owner)
    changed=decide(fresh,owner,"apply-after-conversion","accept")
    assert changed["items"][0]["service_item_id"]=="910002"
    repriced=read("getStaffOrder","/staff/orders/"+original_order["order"]["order_id"],owner)
    assert repriced["order"]["final_receivable_amount"]=="120.00"
    assert repriced["service_record_ids"]==original_order["service_record_ids"]
    service_path="/staff/service-records/"+repriced["service_record_ids"][0]+"/start"
    precheck={part:{"result":"no_obvious_issue"} for part in ("skin","ears","eyes","mouth","nails","coat")}
    precheck["check_kind"]="wash_groom"
    post("startService",service_path,owner,"old-time-start",{"appointment_version":fresh["appointment_version"],
         "service_record_version":"2","pre_service_check_items":precheck},want=409,error="VERSION_CONFLICT")
    awaiting=propose(changed,customer,"race-with-start",slot+timedelta(hours=2))
    ready=Barrier(2)
    def race(action):
        ready.wait()
        try:
            if action=="accept":
                decide(awaiting,owner,"race-accept","accept")
            else:
                post("startService",service_path,owner,"race-start",{"appointment_version":awaiting["appointment_version"],
                     "service_record_version":"2","pre_service_check_items":precheck})
            return True
        except AssertionError as conflict:
            assert conflict.args[0][1:3] in ((409,"VERSION_CONFLICT"),(409,"STATE_CONFLICT")),conflict
            return False
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(race,("accept","start")))==1
    print("PASS existing unstarted order is repriced in place; acceptance and start only allow one transition",flush=True)
    print("PASS originals, proposer permissions, reopening closures, six-hour cutoff and no-show projection",flush=True)

    def deadlocks():
        return int(sql("SELECT COUNT FROM information_schema.INNODB_METRICS WHERE NAME='lock_deadlocks'",admin=True))
    founders=[login("staff",f"founder-{i}",f"founder-{i}") for i in range(2,6)]
    deadlock_base=deadlocks()
    with ThreadPoolExecutor(4) as pool:
        created=list(pool.map(lambda i: post("registerOwnerStore","/owner/store",founders[i],f"create-concurrent-{i}",
                         {"store_name":f"并发社区店{i}","store_address":"本地地址"},want=201),range(4)))
    assert len({row["store_id"] for row in created})==4 and deadlock_base==deadlocks()
    other_owners=[login("staff",f"founder-{i}") for i in range(2,6)]

    config=read("getBusinessSettings","/owner/business-settings",other_owners[0])
    windows=[{"weekday":day,"local_start":f"{hour:02d}:00","local_end":f"{hour+1:02d}:00"}
             for day in range(1,8) for hour in (9,11,13)]
    closures=[{"starts_at":(slot+timedelta(days=i+14)).isoformat(),
               "ends_at":(slot+timedelta(days=i+14,hours=1)).isoformat()} for i in range(101)]
    full={**config,"store_business_hours":windows,"store_temporary_closures":closures[:100]}
    limited=api("replaceBusinessSettings","PUT","/owner/business-settings",**other_owners[0],
                key="m21-settings-limit",body=full)
    assert len(limited["store_business_hours"])==21 and len(limited["store_temporary_closures"])==100
    api("replaceBusinessSettings","PUT","/owner/business-settings",**other_owners[0],key="m21-over-weekly",
        body={**limited,"store_business_hours":windows+[{"weekday":1,"local_start":"15:00","local_end":"16:00"}]},
        want=400,error="INVALID_REQUEST")
    api("replaceBusinessSettings","PUT","/owner/business-settings",**other_owners[0],key="m21-over-closures",
        body={**limited,"store_temporary_closures":closures},want=400,error="INVALID_REQUEST")
    assert read("getBusinessSettings","/owner/business-settings",other_owners[0])==limited
    second_item=post("createServiceItem","/owner/service-items",other_owners[0],"second-store-item",
                     {"business_item_category":"wash","service_item_name":"第二家店洗护","reference_price":"80.00"},want=201)
    another_pet=api("editOwnedPet","PATCH","/customer/pets/910001",**customer,key="m21-edit-for-second-store",
                    body={"row_version":ownpet["row_version"],"pet_name":"另一次提交的称呼"})
    second_store=created[0]["store_id"]
    second_visit=post("createAppointment",f"/customer/stores/{second_store}/appointments",customer,"second-store-appointment",
                      {"appointment_type":"wash","requested_start_at":(slot+timedelta(hours=3)).isoformat(),
                       "items":[{"pet_id":"910001","service_item_id":second_item["service_item_id"]}]},want=201)
    assert read("getStaffAppointment",staff_path(second_visit),other_owners[0])["items"][0]["pet_name"]==another_pet["pet_name"]
    assert read("getStaffAppointment",staff_path(pending_offer),owner)["items"][0]["pet_name"]=="本人宠物"
    read("getStaffAppointment",staff_path(second_visit),owner,want=404,error="NOT_FOUND")

    disabled=post("disableStaff",route+"/disable",owner,"disabled-before-third-store",{"row_version":rejoined["row_version"]})
    first_candidate=login("staff","join")
    second_candidate=login("staff","join-2","join-2")
    shared=post("createStaffInvitation","/owner/staff-invitations",other_owners[0],"cross-account-invite",want=201)
    def actual_race(index, other):
        try:
            return post("acceptStaffInvitation",invites,other,f"distinct-claim-{index}",
                        {"invite_token":shared["invite_token"],"staff_display_name":f"候选人{index}"})
        except AssertionError as failure:
            assert failure.args[0]==("acceptStaffInvitation",409,"STATE_CONFLICT",200),failure
            return None
    with ThreadPoolExecutor(2) as pool:
        distinct=list(pool.map(lambda pair:actual_race(*pair),enumerate((first_candidate,second_candidate))))
    assert sum(row is not None for row in distinct)==1
    if distinct[0] is None:
        another=post("createStaffInvitation","/owner/staff-invitations",other_owners[1],"cross-store-invite",want=201)
        post("acceptStaffInvitation",invites,first_candidate,"join-after-disable-history",
             {"invite_token":another["invite_token"],"staff_display_name":"小方新店"})
    post("restoreStaff",route+"/restore",owner,"block-old-restoration",{"row_version":disabled["row_version"]},
         want=409,error="STATE_CONFLICT")
    read("getStaffWorkbench","/staff/workbench",member,want=401,error="SESSION_REVOKED")
    old_store=created[3]["store_id"]
    sql(f"UPDATE store SET store_status='deactivated' WHERE store_id={old_store}")
    read("getStaffWorkbench","/staff/workbench",other_owners[3],want=401,error="SESSION_REVOKED")
    replacement_store=post("registerOwnerStore","/owner/store",login("staff","founder-5"),"register-after-store-disabled",
                           {"store_name":"停用后新店","store_address":"本地地址"},want=201)
    assert replacement_store["store_id"]!=old_store
    print("PASS concurrent first opening, scheduling limits, two-account invitation and inactive store or staff occupation",flush=True)

    reason_ids=(9007199254740992,9007199254740993)
    for i,appt_id in enumerate(reason_ids):
        sql(f"""INSERT INTO appointment(appointment_id,store_id,customer_id,appointment_type,appointment_status,requested_start_at,created_at)
        VALUES({appt_id},910001,910001,'wash_groom','rejected',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3));
        INSERT INTO appointment_revision(store_id,customer_id,appointment_id,base_appointment_version,revision_kind,revision_status,
          proposed_start_at,initiated_by_type,initiated_by_id,created_at)
        VALUES(910001,910001,{appt_id},1,'initial','rejected',UTC_TIMESTAMP(3),'customer',910001,UTC_TIMESTAMP(3));
        INSERT INTO appointment_revision_item(store_id,customer_id,appointment_revision_id,line_no,store_pet_id,service_item_id,service_item_snapshot)
        VALUES(910001,910001,LAST_INSERT_ID(),1,920001,910001,JSON_OBJECT('appointment_type','wash'));
        INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,new_state,audit_reason,related_request_id,audit_created_at)
        VALUES(910001,'system',1,'appointment.reject','appointment','{appt_id}',JSON_OBJECT(),'large-id-{i}','fixture',UTC_TIMESTAMP(3))""")
    history=read("listStaffAppointments","/staff/appointments?view=history&limit=50",owner)
    reasons={row["appointment_id"]:row["store_response_reason"] for row in history["items"]}
    assert [reasons[str(appt_id)] for appt_id in reason_ids]==["large-id-0","large-id-1"]
    plan=sql("""EXPLAIN FORMAT=JSON SELECT l.audit_reason FROM appointment a JOIN audit_log l ON
      l.store_id=a.store_id AND l.object_type='appointment' AND l.object_id=CAST(a.appointment_id AS CHAR)
      WHERE a.store_id=910001 AND a.appointment_id=9007199254740992
        AND l.action_key='appointment.reject' ORDER BY l.audit_log_id DESC LIMIT 1""")
    assert "ix_audit_object" in plan
    print("PASS distinct 64-bit appointment IDs recover their own reasons; EXPLAIN includes ix_audit_object",flush=True)

    def write_state(row,actor=owner):
        appointment_id=row["appointment_id"]
        detail=read("getStaffAppointment",staff_path(row),actor)
        current_store=detail["store_id"]
        linked=sql(f"""SELECT o.order_id,o.order_status,o.order_amount_version,
          r.service_record_id,r.service_internal_status,r.service_record_version,s.settlement_status
        FROM consumption_order o LEFT JOIN service_record r ON r.store_id=o.store_id AND r.order_id=o.order_id
        LEFT JOIN order_settlement s ON s.store_id=o.store_id AND s.order_id=o.order_id
        WHERE o.store_id={current_store} AND o.appointment_id={appointment_id} ORDER BY r.service_record_id""")
        counts=sql(f"""SELECT
          (SELECT COUNT(*) FROM appointment_revision WHERE store_id={current_store} AND appointment_id={appointment_id}),
          (SELECT COUNT(*) FROM audit_log WHERE store_id={current_store}),
          (SELECT COUNT(*) FROM outbox_event WHERE store_id={current_store})""")
        return detail,linked,counts

    change_slot=slot+timedelta(minutes=45)
    boarding=book("boarding-null-validation",{
        "appointment_type":"boarding","requested_start_at":slot.isoformat(),
        "boarding_checkout_at":(slot+timedelta(days=2)).isoformat(),
        "items":[{"pet_id":"910001","service_item_id":None}],
    })
    refusal={"pet_id":local_id,"boarding_admission_check_status":"no_obvious_issue",
             "boarding_admission_decision":"declined"}
    before=write_state(boarding)
    for key,checks in (("null-checks",None),("null-notes",[{**refusal,"boarding_admission_notes":None}])):
        post("cancelStaffAppointment",staff_path(boarding)+"/cancel",owner,key,
             {"appointment_version":boarding["appointment_version"],"declined_boarding_checks":checks},
             want=400,error="INVALID_REQUEST")
        assert write_state(boarding)==before
    boarding=confirm(boarding,"confirm-null-validation")
    before=write_state(boarding)
    for key,fields in (("null-checkout",{"boarding_checkout_at":None}),
                       ("null-service",{"items":[{"pet_id":local_id,"service_item_id":None}]})):
        propose(boarding,owner,key,change_slot,fields=fields,want=400,error="INVALID_REQUEST")
        assert write_state(boarding)==before
    valid_boarding=propose(boarding,owner,"boarding-fields-omitted",change_slot,
                           fields={"items":[{"pet_id":local_id}]})
    assert valid_boarding["active_proposal"]["boarding_checkout_at"]==boarding["boarding_checkout_at"]
    assert post("cancelStaffAppointment",staff_path(boarding)+"/cancel",owner,"notes-omitted",
                {"appointment_version":valid_boarding["appointment_version"],"audit_reason":None,
                 "declined_boarding_checks":[refusal]})["appointment_status"]=="cancelled"

    linked=confirm(book("linked-null-validation"),"linked-null-confirm")
    post("convertAppointment",staff_path(linked)+"/convert",owner,"linked-null-convert",
         {"appointment_version":linked["appointment_version"]},want=201)
    linked=read("getStaffAppointment",staff_path(linked),owner)
    before=write_state(linked)
    propose(linked,owner,"wash-null-checkout",change_slot,fields={"boarding_checkout_at":None},
            want=400,error="INVALID_REQUEST")
    assert write_state(linked)==before
    propose(linked,owner,"wrong-pet-namespace",change_slot,
            fields={"items":[{"pet_id":booking["items"][0]["pet_id"],
                              "service_item_id":"910001"}]},want=404,error="NOT_FOUND")
    assert write_state(linked)==before
    print("PASS strict appointment nulls, legal omissions and staff pet ID isolation preserve the original records",flush=True)

    # Keep the additional write scenarios on the second store's owner so the first
    # store's owner has room in the rate window for the Vue page probe.
    second_owner=other_owners[0]
    second_appt_path=f"/customer/stores/{second_store}/appointments"
    second_slot=slot+timedelta(hours=3)
    second_change_slot=second_slot+timedelta(minutes=30)
    keep_pet={"pet_id":"910001","service_item_id":second_item["service_item_id"]}
    for decision,actor in (("reject",customer),("withdraw",second_owner)):
        for attempt in range(2):
            tag=f"{decision}-{attempt}"
            active=post("createAppointment",second_appt_path,customer,"cutoff-book-"+tag,
                        {"appointment_type":"wash","requested_start_at":second_slot.isoformat(),
                         "items":[keep_pet]},want=201)
            active=confirm(active,"cutoff-confirm-"+tag,second_owner)
            offered=propose(active,second_owner,"cutoff-propose-"+tag,second_change_slot)
            proposal_id=offered["active_proposal"]["reschedule_proposal_id"]
            sql(f"UPDATE appointment_revision SET change_deadline_at=UTC_TIMESTAMP(3) WHERE appointment_revision_id={proposal_id}")
            try:
                decide(offered,actor,"cutoff-decide-"+tag,decision,want=422,error="TIME_WINDOW_CLOSED")
                break
            except AssertionError as error:
                # The reaper can close the proposal between setting the deadline and sending the request.
                assert error.args[0][1:3]==(409,"STATE_CONFLICT"),error
                assert sql(f"SELECT revision_status FROM appointment_revision WHERE appointment_revision_id={proposal_id}")=="expired"
        else:
            raise AssertionError(f"Could not observe the overdue but pending proposal for {decision}")
        sql(f"UPDATE appointment_revision SET revision_status='expired' WHERE appointment_revision_id={proposal_id}")
        decide(offered,actor,"closed-decide-"+decision,decision,want=409,error="STATE_CONFLICT")
    print("PASS reject and withdraw after deadline, both before and after cleanup",flush=True)

    other_pet=post("createOwnedPet","/customer/pets",customer,"retained-service-pet",
                   {"pet_name":"关联服务的宠物","pet_type":"dog"},want=201)
    remove_pet={"pet_id":other_pet["pet_id"],"service_item_id":second_item["service_item_id"]}
    kept_store_pet=read("getStaffAppointment",staff_path(second_visit),second_owner)["items"][0]["pet_id"]
    for attachment in ("media","weight"):
        row=post("createAppointment",second_appt_path,customer,"retained-service-"+attachment,
                 {"appointment_type":"wash","requested_start_at":second_slot.isoformat(),
                  "items":[keep_pet,remove_pet]},want=201)
        row=confirm(row,"retained-confirm-"+attachment,second_owner)
        order=post("convertAppointment",staff_path(row)+"/convert",second_owner,"retained-convert-"+attachment,
                   {"appointment_version":row["appointment_version"]},want=201)["order"]["order_id"]
        service_id,pet_id=sql(f"""SELECT service_record_id,store_pet_id FROM service_record
        WHERE store_id={second_store} AND order_id={order} AND store_pet_id<>{kept_store_pet}""").split()
        if attachment=="media":
            table="service_media"
            sql(f"""INSERT INTO service_media(store_id,service_record_id,comparison_group,media_side,media_ref,recorded_at)
            VALUES({second_store},{service_id},'skin','before','synthetic-fixture',UTC_TIMESTAMP(3))""")
        else:
            table="pet_weight_record"
            sql(f"""INSERT INTO pet_weight_record(store_id,store_pet_id,service_record_id,weight_value,
              weight_measured_at,weight_source_type,created_at)
            VALUES({second_store},{pet_id},{service_id},5.000,UTC_TIMESTAMP(3),'service',UTC_TIMESTAMP(3))""")
        current=read("getStaffAppointment",staff_path(row),second_owner)
        removal=propose(current,customer,"retained-propose-"+attachment,second_change_slot,
                        fields={"items":[keep_pet]})
        before=write_state(current,second_owner)
        decide(removal,second_owner,"retained-accept-"+attachment,"accept",want=409,error="STATE_CONFLICT")
        assert write_state(current,second_owner)==before
        assert sql(f"SELECT COUNT(*) FROM {table} WHERE store_id={second_store} AND service_record_id={service_id}")=="1"
    print("PASS removing pets with service photos or weight records preserves the original order and service",flush=True)

    conflict=exchange("customer","conflict")
    proof=api("verifyWeChatPhone","POST","/auth/wechat/phone",token=conflict["challenge_token"],
              body={"wx_phone_code":"local-conflict-phone"})
    kwargs={"audience":"customer","token":proof["challenge_token"]}
    assert proof["state"]=="rebind_required"
    rebound=post("confirmWeChatRebind","/auth/wechat/rebind",kwargs,"confirm-rebind",{"confirmed":True})
    assert rebound["context"]["platform_user_id"]=="910001"
    read("getSessionContext","/auth/session",customer,want=401,error="SESSION_REVOKED")
    post("confirmWeChatRebind","/auth/wechat/rebind",kwargs,"confirm-rebind",{"confirmed":True},want=401,error="INVALID_AUTH_PROOF")
    live={"token":rebound["access_token"]}
    assert read("getOwnAppointment",own_path(rejected),live)["appointment_status"]=="rejected"
    api("logoutSession","DELETE","/auth/session",**live,want=204)
    read("getSessionContext","/auth/session",live,want=401,error="SESSION_REVOKED")
    # The existing M1 page probe runs after this scenario in the same isolated database.
    sql("UPDATE wechat_binding SET openid='newpet-k1-customer' WHERE platform_user_id=910001 AND appid='YOUR_CUSTOMER_APPID'")
    overlaps={"exchangeWeChat","verifyWeChatPhone","getSessionContext","getOwnAppointment","confirmAppointment","createAppointment","createOwnedPet",
              "getStaffAppointment","getStaffOrder","convertAppointment","startService","listStaffAppointments","listPublicStores"}
    assert len(seen-overlaps)==35,(len(seen-overlaps),sorted(seen-overlaps))
    print("PASS M2.1 35/35 successful operation schemas; same-account rebind and logout revocation",flush=True)


if __name__=="__main__":
    main(exercise, "verify_m2_1_clients.cjs")
