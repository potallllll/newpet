"""ST11/ST12 truthful authorised membership and store creation; never touches an external store."""
import os,subprocess
from verify_k2 import main,http_client,ROOT
from unified_login import identity
def scenario(base,sql):
    assert base.startswith("http://127.0.0.1:");api=http_client(base,set())
    owner=identity(api,"owner","staff")
    viewer=identity(api,"customer","customer");founder=identity(api,"join","customer")
    def me(who):return api("getSessionContext","GET","/auth/session",**who)
    people=[me(viewer),me(founder)]
    assert all(not s.get("staff_context") for s in people) and len({s["platform_user_id"] for s in people})==2
    original=int(sql("SELECT COUNT(*) FROM store"));invite=api("createStaffInvitation","POST","/owner/staff-invitations",**owner,key="ui-real-invite",body={},want=201)
    for mode,name,prior in zip(("join","new-store"),("customer","join"),people):
        subprocess.run(["node",str(ROOT/"tests/verify_miniapp_design_ui.cjs"),base],cwd=ROOT,env={**os.environ,"UI_DESIGN_SCENARIO":"onboarding-real","UI_ENTRY_MODE":mode,"UI_TEST_INVITE":invite["invite_token"] if mode=="join" else ""},check=True,timeout=140)
        s=me(identity(api,name,"customer"));role=s["staff_context"]
        assert s["platform_user_id"]==prior["platform_user_id"] and role["role_key"]==("store_staff" if mode=="join" else "merchant_owner")
        assert sql("SELECT COUNT(*) FROM staff WHERE platform_user_id="+s["platform_user_id"]+" AND store_id="+role["store_id"]+" AND staff_role='"+role["role_key"]+"' AND staff_status='active'")=="1"
        if mode=="join":
            assert role["store_id"]=="910001" and sql("SELECT staff_display_name FROM staff WHERE store_id="+role["store_id"]+" AND platform_user_id="+s["platform_user_id"])=="云端入职复验" and int(sql("SELECT COUNT(*) FROM store"))==original
        else:
            assert role["store_id"]!="910001" and int(sql("SELECT COUNT(*) FROM store"))==original+1
            assert sql("SELECT store_name FROM store WHERE store_id="+role["store_id"])=="云端核验宠物店"
    print("PASS independently reauthenticated both people: one genuine staff affiliation and one new store with one active owner, persistence plus role-based UI checked.")
if __name__=="__main__":main(scenario,client_probe=None)
