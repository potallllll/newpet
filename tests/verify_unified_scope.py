"""Verify the authorized delta against the actual dual-app main, not a hand-built permission list."""
import csv,io,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE="7cd5b5b7b3d26ec6577c55974e2193e16dac1c1c"
SINGLE="849bab8e1bc5e666957d66b7be7c47726e09ae8d"
def original(p,revision=BASE):return subprocess.check_output(["git","show",revision+":"+p],cwd=ROOT)

def openid_delta(before,after):
    """Do not relax any existing business guard, authorization field or route."""
    auth_fields={
        "exchangeWeChat": {"x-access","x-storage"},
        "verifyWeChatPhone": {"security","x-access","x-storage"},
        "confirmWeChatRebind": {"x-access","x-storage"},
        "getSessionContext": {"responses","security","summary","x-access","x-storage"},
        "logoutSession": {"security","x-access","x-storage"},
    }
    cancel="/auth/wechat/rebind/cancel"
    assert after["paths"].keys()==before["paths"].keys() | {cancel}
    assert after["paths"][cancel].keys()=={"post"}
    op=after["paths"][cancel]["post"]
    assert op["operationId"]=="cancelWeChatRebind" and "204" in op["responses"] and "200" not in op["responses"]
    assert op["security"]==[{"WechatAccess":[]}] and op["x-access"]["audience"]==["customer"]
    for path,methods in before["paths"].items():
        assert methods.keys()==after["paths"][path].keys()
        for method,b in methods.items():
            a=after["paths"][path][method]
            name=b["operationId"]
            if name in auth_fields:
                expected=auth_fields[name]
                assert {k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)}==expected,name
                assert a["x-access"]["audience"]==b["x-access"]["audience"]
            else:
                supplemented=b["x-access"]["policy"] in ("user","customer","staff","owner")
                if supplemented:
                    assert a=={**b,"x-business-errors":[*b["x-business-errors"],"PHONE_BINDING_REQUIRED"]},name
                else:
                    assert a==b,name
    for section in before["components"]:
        a,b=after["components"][section],before["components"][section]
        if section=="schemas":
            assert set(a)-set(b)=={"WechatSession","WechatSessionContext","SessionContext","RebindCancel"}
            assert set(b)-set(a)=={"MobileChallenge"}
            assert {k for k in a.keys()&b.keys() if a[k]!=b[k]}=={"Problem","ExchangeResult"}
        elif section=="securitySchemes":
            assert set(a)-set(b)=={"WechatAccess"} and not set(b)-set(a)
            assert {k for k in b if a[k]!=b[k]}=={"MiniappAccess"}
        else:assert a==b,section
    assert {k:v for k,v in after.items() if k not in ("paths","components")}=={k:v for k,v in before.items() if k not in ("paths","components")}
def check():
    source="contracts/openapi.batch-a.json"
    before=json.loads(original(source));after=json.loads(original(source,SINGLE))
    openid_delta(after,json.loads((ROOT/source).read_bytes()))
    switch=after["paths"].pop("/auth/session/switch")
    assert list(switch)==["post"] and switch["post"]["operationId"]=="switchSessionContext"
    assert set(after["components"]["schemas"].pop("ContextSwitch")["properties"])=={"target_context"}
    header="header_X_Miniapp_Client"
    before["components"]["parameters"][header].pop("description")
    after["components"]["parameters"][header].pop("description")
    enroll={"/staff-invitations/accept","/staff-invitations/preview","/owner/store"}
    login={"/auth/wechat/exchange","/auth/wechat/phone","/auth/wechat/rebind"}
    for path in enroll|login:
        b=before["paths"][path]["post"]["x-access"];a=after["paths"][path]["post"]["x-access"]
        assert a["audience"]==(["customer","staff"] if path in enroll else ["customer"])
        b["audience"]=a["audience"]
    assert after==before, "an unrelated API, permission, request, error or financial schema changed"
    matrix="contracts/authorization-matrix.csv"
    def rows(b):return {r["operation_id"]:r for r in csv.DictReader(io.StringIO(b.decode("utf8")))}
    old=rows(original(matrix));new=rows(original(matrix,SINGLE));latest=rows((ROOT/matrix).read_bytes())
    cancel=latest.pop("cancelWeChatRebind")
    assert cancel["method"]=="POST" and cancel["path"]=="/auth/wechat/rebind/cancel" and cancel["policy"]=="wechat"
    assert new.keys()==latest.keys()
    identity={"exchangeWeChat","verifyWeChatPhone","confirmWeChatRebind","getSessionContext","logoutSession"}
    for name,a in latest.items():
        b=new[name];delta={key for key in b if a[key]!=b[key]}
        assert delta <= ({"object_scope","policy","v001_binding"} if name in identity else set()),name
    new.pop("switchSessionContext")
    for op in old:
        if old[op]["path"] in enroll|login:old[op]["audiences"]=new[op]["audiences"]
    assert old==new
    for p in sorted((ROOT/"backend/src/main/resources/db/migration").glob("V00[1234]__*.sql")):
        assert original(p.relative_to(ROOT).as_posix(),SINGLE)==p.read_bytes(),p.name
    # Every versioned migration must materialize byte-for-byte on a fresh clone
    # (including Windows installations with core.autocrlf=true).
    for migration in sorted((ROOT/"backend/src/main/resources/db/migration").glob("V*__*.sql")):
        relative = migration.relative_to(ROOT).as_posix()
        assert subprocess.check_output(["git","check-attr","text","--",relative],cwd=ROOT,text=True).rstrip().endswith(": text: unset"),relative
        assert migration.read_bytes() == subprocess.check_output(["git","show","HEAD:"+relative],cwd=ROOT),relative
    print("PASS exact baseline: all",len(old),"original operations, 4 frozen SQL files, financial schemas, owner permissions, object guards and idempotency: unchanged outside the enumerated identity changes, including restricted sessions and explicit phone gates.")
if __name__=="__main__":check()
