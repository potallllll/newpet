"""Verify the authorized delta against the actual dual-app main, not a hand-built permission list."""
import csv,io,json,subprocess
from copy import deepcopy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE="7cd5b5b7b3d26ec6577c55974e2193e16dac1c1c"
SINGLE="849bab8e1bc5e666957d66b7be7c47726e09ae8d"
OPENID="1cad5a4631c63a876a7d50f3c71df3ef851c03c8"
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
def viewed_delta(before,after):
    """Only the user-approved GET projection changes after the exact OpenID-first main."""
    expected=deepcopy(before)
    schema=expected["components"]["schemas"]["CustomerService"]
    name="service_result_viewed"
    assert name not in schema["properties"] and name not in schema["required"]
    schema["properties"][name]={"type":"boolean","readOnly":True,
        "description":"仅当顾客本人已查看当前已发布的完成版本时为 true。读取此字段不更新查看事实。"}
    schema["required"].append(name)
    schema["allOf"].append({"if":{"properties":{"service_customer_status":{"not":{"const":"completed"}}},
        "required":["service_customer_status"]},"then":{"properties":{name:{"const":False}}}})
    assert after==expected, "unauthorized change outside the single exact read-only service-result field"

def manual_delta(before,after):
    # No financial/store capability gains: allow only an explicitly enumerated
    # auth delta, and assert both new entry points still require the correct principals.
    d=deepcopy(after)
    new={"/auth/wechat/enter-phone":("enterCustomerMobile","WechatAccess","wechat","EnteredMobile"),
         "/auth/wechat/verify-entered-phone":("verifyEnteredCustomerMobile","MiniappAccess","customer","WeChatPhone")}
    for path,(op,security,policy,body) in new.items():
        methods=d["paths"].pop(path); assert list(methods)==["post"]
        x=methods["post"]; assert x["operationId"]==op and x["security"]==[{security:[]}]
        assert x["x-access"]["policy"]==policy and x["x-access"]["audience"]==["customer"] and x["x-access"]["permission_key"] is None
        assert x["requestBody"]["content"]["application/json"]["schema"]=={"$ref":"#/components/schemas/"+body}
        assert x["responses"]["200"]["content"]["application/json"]["schema"]["properties"]["data"]=={"$ref":"#/components/schemas/Session"}
    for path in ("/owner/store","/staff-invitations/preview","/staff-invitations/accept","/auth/session/switch"):
        assert d["paths"][path]["post"]["x-business-errors"].pop()=="VERIFIED_PHONE_REQUIRED"
    d["paths"]["/auth/wechat/exchange"]["post"]["x-access"]["scope"]=before["paths"]["/auth/wechat/exchange"]["post"]["x-access"]["scope"]
    schemas=d["components"]["schemas"]
    assert schemas["Problem"]["properties"]["code"]["enum"][-2:]==["MOBILE_UNAVAILABLE","VERIFIED_PHONE_REQUIRED"]
    del schemas["Problem"]["properties"]["code"]["enum"][-2:]
    m=schemas.pop("EnteredMobile");assert m["required"]==["mobile"] and not m["additionalProperties"] and set(m["properties"])=={"mobile"}
    assert m["properties"]["mobile"]["pattern"]=="^(?:[+]86)?1[3-9][0-9]{9}$"
    ctx=schemas["UserContext"]
    assert ctx["properties"].pop("phone_status")["const"]=="self_reported"
    assert ctx.pop("allOf")==[{"if":{"required":["phone_status"]},"then":{"properties":{"entry_mode":{"const":"customer"},"staff_context":{"type":"null"}}}}]
    assert d==before, "unapproved differences outside R65 phone policy"

def check():
    source="contracts/openapi.batch-a.json"
    before=json.loads(original(source));after=json.loads(original(source,SINGLE))
    published=json.loads(original(source,OPENID));candidate=json.loads((ROOT/source).read_bytes())
    openid_delta(after,published)
    r64="fc6a405c0cdc24847bdb99db4f7e1bab8fe43749"
    prior_candidate=json.loads(original(source,r64))
    viewed_delta(published,prior_candidate)
    r65="8f3ea532da09ecd37e7ca612d12f50397592ef97"
    registered=json.loads(original(source,r65))
    manual_delta(prior_candidate,registered)
    def geo_delta(doc):
        changed=deepcopy(doc)
        props=changed["components"]["schemas"]["StoreBrief"]["properties"]
        for suffix,limit in [("latitude",90),("longitude",180)]:
            column=props.pop("store_gcj02_"+suffix)
            assert column["type"]==["number","null"] and (column["minimum"], column["maximum"])==(-limit,limit) and len(column["description"])>0
        assert changed==registered, "unapproved differences beyond storefront position"
    r68="8fdd89433f16ebea84fb664484b4dcac4333bd4c"
    geo=json.loads(original(source,r68))
    geo_delta(geo)
    def r69_delta(doc):
        expected=deepcopy(geo)
        schemas=expected["components"]["schemas"]
        ctx=schemas["UserContext"]
        ctx["properties"]["phone_status"]["description"]="手工录入的本人联系方式，未核验。经营资格仅来自当前有效任职、合法创建新门店或本人确认有效入职邀请；不依据号码认领任何身份，历史已核验账号沿用原响应。"
        ctx["allOf"]=[{'if': {'properties': {'entry_mode': {'const': 'customer'}}, 'required': ['entry_mode']}, 'then': {'properties': {'staff_context': {'type': 'null'}}}, 'else': {'properties': {'staff_context': {'$ref': '#/components/schemas/RoleContext'}}}}]
        for name in ("InvitePreview","StaffDirectoryEntry"):
            schema=schemas[name];mobile=schema["properties"]["verified_mobile"]
            mobile["type"]=["string","null"]
            mobile["description"]="原生核验号码；未核验时为 null，绝不将自报号码冒充已核验。"
            schema["properties"]["contact_mobile"]={"type":"string","minLength":1,"maxLength":24,"description":"仅手机号未核验的当前本人或本店员工存在时返回的联系方式，不是认证凭证。"}
            schema["properties"]["phone_status"]={"type":"string","const":"self_reported","description":"仅未核验号码返回。历史已核验字段及形状不变。"}
            schema["allOf"]=[{"if":{"properties":{"verified_mobile":{"type":"null"}},"required":["verified_mobile"]},"then":{"required":["contact_mobile","phone_status"]},"else":{"not":{"anyOf":[{"required":["contact_mobile"]},{"required":["phone_status"]}]}}}]
        for path in ("/staff-invitations/preview","/staff-invitations/accept","/owner/store","/auth/session/switch"):
            op=expected["paths"][path]["post"]
            op["x-business-errors"].remove("VERIFIED_PHONE_REQUIRED")
        expected["paths"]["/staff-invitations/preview"]["post"]["x-access"]["scope"]="持有效邀请；仅显示邀请目标门店及本人已登记联系方式（核验状态真实标记）"
        assert doc==expected, "unapproved differences beyond R69 operating identity/contact projection"
    r69_delta(candidate)
    def reject(fn):
        edited=deepcopy(candidate);fn(edited)
        try:r69_delta(edited)
        except AssertionError:return
        raise AssertionError("negative scope mutation erroneously accepted")
    for mutation in (
        lambda d:d["components"]["schemas"]["CustomerService"]["properties"]["service_result_viewed"].update(readOnly=False),
        lambda d:d["components"]["schemas"]["CustomerService"]["allOf"].pop(),
        lambda d:d["components"]["schemas"]["StaffService"]["properties"].update(service_result_viewed={"type":"boolean"}),
        lambda d:d["paths"]["/customer/stores/{store_id}/service-records/{service_record_id}"]["get"].update(security=[]),
    ):reject(mutation)
    # No change to field transport or financial/auth data beyond the one derived read.
    trace="contracts/field-trace.csv"
    def parsed(raw):return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    prior,now=parsed(original(trace,OPENID)),parsed(original(trace,r64))
    fresh=parsed((ROOT/trace).read_bytes())
    geo_trace=parsed(original(trace,r68))
    assert geo_trace[:len(now)]==now and [r["api_property"] for r in geo_trace[len(now):]]==["mobile","phone_status","store_gcj02_latitude","store_gcj02_longitude"]
    expected_trace=deepcopy(geo_trace)
    i=next(i for i,r in enumerate(expected_trace) if r["api_property"]=="phone_status")
    expected_trace[i]["schemas"]="UserContext | InvitePreview | StaffDirectoryEntry"
    expected_trace[i]["note"]="自报联系方式未核验标记；经营资格来自有效任职，不以手机号声明授权。"
    expected_trace.insert(i+1,dict(api_property="contact_mobile",registered_field_ids="",status="",mapping_class="transport_or_projection",schemas="InvitePreview | StaffDirectoryEntry",note="仅未核验时按本人邀请预览或本店老板员工列表授权显示自报联系方式；不可充作verified_mobile。"))
    assert fresh==expected_trace, "unapproved field trace mutation"
    additions=[r for r in now if list(r.values())[0]=="service_result_viewed"]
    assert len(additions)==1 and list(additions[0].values())[1:5]==["F-SVC-024","S","registry","CustomerService"]
    assert [r for r in now if r not in additions]==prior
    frozen="backend/src/main/resources/db/migration"
    recorded=subprocess.check_output(["git","ls-tree","--name-only",OPENID+":"+frozen],cwd=ROOT,text=True).splitlines()
    assert sorted(p.name for p in (ROOT/frozen).glob("V*__*.sql"))==sorted([n for n in recorded if n.startswith("V") and n.endswith(".sql")]+["V006__customer_self_reported_mobile.sql","V007__verified_store_coordinates.sql"])
    for n in recorded:
        if n.startswith("V") and n.endswith(".sql"):assert (ROOT/frozen/n).read_bytes()==original(frozen+"/"+n,OPENID),n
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
    old_geo_matrix=rows(original(matrix,r68))
    expected_geo_matrix=deepcopy(old_geo_matrix)
    expected_geo_matrix["previewStaffInvitation"]["object_scope"]="持有效邀请；仅显示邀请目标门店及本人已登记联系方式（核验状态真实标记）"
    assert latest==expected_geo_matrix, "unapproved authorization matrix change"
    latest=old_geo_matrix # continue checking all historical identity changes against their pinned snapshots
    r64matrix=rows(original(matrix,r64)); assert set(latest)-set(r64matrix)=={"enterCustomerMobile","verifyEnteredCustomerMobile"}
    assert all(latest[name]==r64matrix[name] for name in r64matrix if name!="exchangeWeChat")
    assert latest["exchangeWeChat"]=={**r64matrix["exchangeWeChat"],"object_scope":candidate["paths"]["/auth/wechat/exchange"]["post"]["x-access"]["scope"]}
    latest=r64matrix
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
    print("PASS exact baseline: all",len(old),"original operations, 5 frozen SQL files, financial schemas, owner permissions, object guards and idempotency: unchanged outside the enumerated identity changes, including restricted sessions, exact phone registration, read-only customer result, geo and R69 operating identity deltas.")
if __name__=="__main__":check()
