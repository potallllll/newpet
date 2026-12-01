"""M2.1 executable HTTP acceptance against an isolated MySQL/Redis/JAR stack."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from urllib.parse import quote

from verify_k2 import http_client, main

CHINA=timezone(timedelta(hours=8))


def exercise(base,sql):
    seen=set()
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
    store_id=owner_context["store_id"]
    appt_path=f"/customer/stores/{store_id}/appointments"

    def post(op,path,actor,key,body=None,**kwargs):
        return api(op,"POST",path,**actor,key="m21-"+key,body=body,**kwargs)
    def read(op,path,actor,**kwargs):
        return api(op,"GET",path,**actor,**kwargs)

    founded=post("registerOwnerStore","/owner/store",founder,"found",{"store_name":"M2社区店","store_address":"合成地址"},want=201)
    assert founded==post("registerOwnerStore","/owner/store",founder,"found",{"store_name":"M2社区店","store_address":"合成地址"},want=201)
    founder=login("staff","founder","founder")
    assert read("getBusinessSettings","/owner/business-settings",founder)["store_business_hours"]==[]
    one=post("createStaffInvitation","/owner/staff-invitations",owner,"invite",want=201)
    assert post("createStaffInvitation","/owner/staff-invitations",owner,"invite",want=201)==one
    token=one["invite_token"]
    preview=post("previewStaffInvitation","/staff-invitations/preview",member,"preview",{"invite_token":token})
    assert preview["store_id"]==store_id and preview["verified_mobile"].endswith("0004")
    assert sql(f"SELECT TIMESTAMPDIFF(HOUR,created_at,staff_invitation_expires_at) FROM staff_invitation WHERE staff_invitation_id={one['staff_invitation_id']}")=="12"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='staff_invite.create' AND JSON_CONTAINS_PATH(new_state,'one','$.invite_token')")=="0"
    assert sql("SELECT COUNT(*) FROM invite_replay_secret")=="1"

    # Two authenticated accounts race the same invite, one is the only eligible candidate.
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
    name=api("changeOwnDisplayName","PATCH","/staff/me/display-name",**member,key="m21-name",
             body={"row_version":own["row_version"],"staff_display_name":"小方店员","audit_reason":None})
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
    rejoined=post("acceptStaffInvitation",invites,disabled_login,"rejoin",
                  {"invite_token":fresh_invite["invite_token"],"staff_display_name":"重返门店"})
    assert rejoined["staff_id"]==staff_id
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

    ownpet=api("editOwnedPet","PATCH","/customer/pets/910001",**customer,key="m21-edit-pet",
               body={"row_version":"1","pet_name":"本人宠物","pet_breed":None})
    assert ownpet["pet_name"]=="本人宠物" and ownpet["pet_breed"] is None
    local=post("createLocalCustomer","/staff/customers",member,"create-local",{"customer_name":"本地熟客","customer_contact_wechat":"localfixture"},want=201)
    cpath="/staff/customers/"+local["customer_id"]
    localpet=post("createLocalPet",cpath+"/pets",member,"create-local-pet",{"pet_name":"附近的小猫","pet_type":"cat","pet_breed":"不详"},want=201)
    assert read("getLocalCustomer",cpath,member)["pets"]==[localpet]
    assert read("listStoreCustomers","/staff/customers?query="+quote("附近的小猫"),member)["items"][0]["customer_id"]==local["customer_id"]
    read("getLocalCustomer",cpath,founder,want=404,error="NOT_FOUND")
    post("createLocalCustomer","/staff/customers",member,"duplicate-mobile",
         {"customer_name":"相同手机号","customer_contact_mobile":"19900000001"},want=409,error="CUSTOMER_LINK_REQUIRED")

    slot=(datetime.now(CHINA)+timedelta(days=3)).replace(hour=10,minute=13,second=0,microsecond=0)
    booking={"appointment_type":"wash","requested_start_at":slot.isoformat(),"items":[{"pet_id":"910001","service_item_id":"910001"}]}
    def book(tag): return post("createAppointment",appt_path,customer,tag,booking,want=201)
    def staff_path(row): return "/staff/appointments/"+row["appointment_id"]
    def own_path(row): return appt_path+"/"+row["appointment_id"]
    def confirm(row,tag): return post("confirmAppointment",staff_path(row)+"/confirm",owner,tag,{"appointment_version":row["appointment_version"]})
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
    assert any(x["resource_id"]==open_app["appointment_id"] for x in read("getStaffWorkbench","/staff/workbench",owner)["pending_appointment"])
    pending=propose(open_app,customer,"replace-pending",slot+timedelta(minutes=30))
    assert pending["active_proposal"] is None and pending["appointment_status"]=="pending"
    confirmed=confirm(pending,"confirm")
    actual=confirmed["confirmed_start_at"]
    target=slot+timedelta(hours=2)
    proposal=propose(confirmed,customer,"customer-change",target)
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
    api("replaceBusinessSettings","PUT","/owner/business-settings",**owner,key="m21-hours-open",
        body={**latest,"store_temporary_closures":[]})
    local_id=sql("SELECT store_pet_id FROM store_pet WHERE store_id=910001 AND owner_pet_id=910001")
    hint=post("matchQuickOrderAppointment","/staff/appointments/match",owner,"match",
              {"customer_id":"910001","pet_ids":[local_id],"arrival_at":target.isoformat()})
    assert hint["match_token"] and any(r["appointment_id"]==update["appointment_id"] for r in hint["items"])
    page=read("listOwnAppointments",appt_path+"?limit=1",customer)
    assert page["items"][0]["appointment_id"]==update["appointment_id"]

    boundary=confirm(book("boundary"),"confirm-boundary")
    sql(f"UPDATE appointment SET confirmed_start_at=UTC_TIMESTAMP(3)+INTERVAL 6 HOUR WHERE appointment_id={boundary['appointment_id']}")
    propose(boundary,customer,"six-hours",slot,want=422,error="TIME_WINDOW_CLOSED")
    cancelled=post("cancelCustomerAppointment",own_path(boundary)+"/cancel",customer,"cancel-inside-six",
                   {"appointment_version":boundary["appointment_version"]})
    assert cancelled["appointment_status"]=="cancelled"
    no_show=confirm(book("no-show"),"confirm-no-show")
    post("markAppointmentNoShow",staff_path(no_show)+"/mark-no-show",owner,"too-early",{"appointment_version":"2"},want=409,error="STATE_CONFLICT")
    sql(f"UPDATE appointment SET confirmed_start_at=UTC_TIMESTAMP(3)-INTERVAL 1 SECOND WHERE appointment_id={no_show['appointment_id']}")
    assert read("getOwnAppointment",own_path(no_show),customer)["appointment_status"]=="confirmed"
    missed=post("markAppointmentNoShow",staff_path(no_show)+"/mark-no-show",owner,"mark-no-show",{"appointment_version":"2"})
    assert missed["appointment_cancel_reason"]=="no_show" and missed["appointment_status"]=="cancelled"
    rejected=book("rejected")
    decline=post("rejectAppointment",staff_path(rejected)+"/reject",owner,"reject",
                 {"appointment_version":"1","store_response_reason":"临时无法接待"})
    assert decline["appointment_status"]=="rejected"
    assert read("getOwnAppointment",own_path(rejected),customer)["store_response_reason"]=="临时无法接待"
    ended=post("cancelStaffAppointment",staff_path(update)+"/cancel",owner,"staff-cancel",
               {"appointment_version":user_reject["appointment_version"],"audit_reason":None})
    assert ended["appointment_status"]=="cancelled"
    old=confirm(book("converted-offer"),"confirm-converted")
    pending_change=propose(old,customer,"before-conversion",slot+timedelta(hours=1),
                           fields={"items":[{"pet_id":"910001","service_item_id":"910002"}]})
    original_order=post("convertAppointment",staff_path(old)+"/convert",owner,"early-conversion",
                        {"appointment_version":pending_change["appointment_version"]},want=201)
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
    from threading import Barrier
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
    overlaps={"exchangeWeChat","verifyWeChatPhone","getSessionContext","getOwnAppointment","confirmAppointment","createAppointment",
              "getStaffAppointment","getStaffOrder","convertAppointment","startService"}
    assert len(seen-overlaps)==35,(len(seen-overlaps),sorted(seen-overlaps))
    print("PASS M2.1 35/35 successful operation schemas; same-account rebind and logout revocation",flush=True)


if __name__=="__main__":
    main(exercise, "verify_m2_1_clients.cjs")
