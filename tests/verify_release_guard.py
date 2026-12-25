"""Exercise the release gate on separate synthetic build outputs and policies."""

import json
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "scripts/check_miniapp_release.py"
CUSTOMER = "wx0000000000000001"
STAFF = "wx0000000000000002"
TEST = "wx0000000000000003"


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def main():
    import sys, shutil
    sys.path.insert(0,str(ROOT/"scripts"))
    from check_miniapp_release import check_release,GateError
    base="https://newpet-fixture.corpdomain.net/api/v1"
    official="wx"+secrets.token_hex(8)
    registry=json.loads((ROOT/"infra/wechat/development-appids.json").read_bytes())["known_test_appids"]
    with TemporaryDirectory() as t:
        w=Path(t); app=w/"native";app.mkdir()
        policy=w/"policy.json"; backend=w/"effective.json";receipt=w/"receipt.json"
        import hashlib
        key=w/"fixture-signing-key.pem";pub=w/"approved-public.pem";signature=w/"receipt.sig"
        subprocess.run(["openssl","genpkey","-algorithm","EC","-pkeyopt","ec_paramgen_curve:P-256","-out",str(key)],check=True,capture_output=True)
        subprocess.run(["openssl","pkey","-in",str(key),"-pubout","-out",str(pub)],check=True,capture_output=True)
        metadata={"source_commit":"a"*40,"known_test_api_bases":["https://stage.corpdomain.net/api/v1"],"approval_key_sha256":hashlib.sha256(pub.read_bytes()).hexdigest()}
        p={**metadata,"environment":"production","official_appid":official,"known_test_appids":registry,"api_base":base}
        b={"source_commit":metadata["source_commit"],"auth_environment":"production","mock_auth_enabled":False,"appid":official,"api_base":base}
        project={"appid":official,"compileType":"miniprogram","setting":{"urlCheck":True,"ignoreDevUnusedFiles":False}}
        paths=["pages/index/index","workbench/pages/index/index","workbench/pages/entry/index"]
        manifest={"pages":paths[:1],"subPackages":[{"root":"workbench","pages":[x[len("workbench/"):] for x in paths[1:]]}]}
        def save(rel,obj):
            dest=app/rel;dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(obj if isinstance(obj,str) else json.dumps(obj),encoding="utf8")
        def reset():
            save("project.config.json",project);save("app.json",manifest)
            save("app.js","App({});");save("common/vendor.js",'const base='+json.dumps(base)+'.replace(/\\/$/,"");')
            anchors=[("customer-wallet","customer-history","customer-products","customer-coupons"),
                     ("staff-wallet","staff-performance","staff-boarding","staff-refunds","staff-stock","owner-coupon-templates"),()]
            for route,names in zip(paths,anchors):
                save(route+".json",{"usingComponents":{n:"./"+n for n in names}})
                save(route+".wxml","<view/>");save(route+".js","Page({});")
                for name in names:
                    child=str(Path(route).parent/name)
                    save(child+".json",{"component":True});save(child+".js","Component({});");save(child+".wxml","<view/>")
            write_json(policy,p);write_json(backend,b)
        count=0
        def gate(valid,label,**changes):
            nonlocal count
            opts=dict(mode="release",phase="build",artifact=app,release_policy=policy,backend_effective=backend,approved_receipt=None)
            try:r=check_release(**(opts|changes))
            except (GateError,ValueError,OSError,KeyError):
                assert not valid,label
                r=None
            else:assert valid,label
            count+=1;print("PASS",label);return r
        reset();approved=gate(True,"one compiled application / independent effective backend")
        write_json(receipt,approved)
        subprocess.run(["openssl","dgst","-sha256","-sign",str(key),"-out",str(signature),str(receipt)],check=True,capture_output=True)
        gate(False,"unsigned receipt",phase="upload",approved_receipt=receipt)
        gate(True,"unchanged independently signed receipt",phase="upload",approved_receipt=receipt,trusted_signoff_key=pub,receipt_signature=signature)
        bad=w/"bad.sig";bad.write_bytes(b"not-signed")
        gate(False,"incorrect signature",phase="upload",approved_receipt=receipt,trusted_signoff_key=pub,receipt_signature=bad)
        gate(False,"no approved receipt",phase="upload");gate(False,"development cannot release",mode="development")
        for id in [CUSTOMER,STAFF,TEST,*registry,"wx7100000000000011","wx7200000000000022","touristappid","YOUR_UNIFIED_APPID"]:
            reset();save("project.config.json",project|{"appid":id});write_json(policy,p|{"official_appid":id})
            write_json(backend,b|{"appid":id});gate(False,"known test, placeholder or tourist")
        for changes in [{"official_appid":"wx"+secrets.token_hex(8)},{"environment":"integration"},{"known_test_appids":[]},
                        {"known_test_api_bases":[base]},{"official_appids":{"customer":official,"staff":official}}]:
            reset();write_json(policy,p|changes);gate(False,"wrong protected policy")
        for changes in [{"auth_environment":"integration"},{"appid":"wx"+secrets.token_hex(8)},{"mock_auth_enabled":True},
                        {"api_base":"https://other.invalid/api/v1"},{"app_secret":"not allowed"}]:
            reset();write_json(backend,b|changes);gate(False,"effective backend inconsistent")
        for invalid in ("http://shop.site/api/v1","https://api.example.com/api/v1","https://api.fixture.invalid/api/v1",
                        "https://localhost/api/v1","https://api.shop.site:8000/api/v1","https://127.0.0.1/api/v1"):
            reset();write_json(backend,b|{"api_base":invalid});write_json(policy,p|{"api_base":invalid});gate(False,"unapproved API origin")
        for settings in ({},{"urlCheck":False},{"urlCheck":"true"},{"urlCheck":1},{"urlCheck":True,"ignoreDevUnusedFiles":True}):
            reset();save("project.config.json",project|{"setting":settings});gate(False,"insecure domain/pruning setting")
        reset();save("project.config.json",project|{"miniprogramRoot":"elsewhere/"});gate(False,"redirected root")
        for f in ["app.js",paths[0]+".js",paths[1]+".wxml",paths[2]+".json","workbench/pages/index/staff-wallet.wxml"]:
            reset();(app/f).unlink();gate(False,"missing original entry");save(f," ");gate(False,"empty entry")
        for invalid in ([],["../escape"],[{}],["pages/index/index","pages/index/index"]):
            reset();save("app.json",manifest|{"pages":invalid});gate(False,"invalid main entry")
        reset();save("app.json",'{"pages":[],"pages":[]}');gate(False,"duplicate json key")
        for f,payload in [("project.private.config.json","{}"),("secret.pem","private"),("extra.js","NEWPET_APP_SECRET"),
                          ("extra.js","---"+"--BEGIN PRIVATE KEY-----")]:
            reset();save(f,payload);gate(False,"private project override/credential");(app/f).unlink()
        reset();save("app.json",{"pages":paths[:1]});gate(False,"workbench omitted")
        reset();save(paths[1]+".json",{"usingComponents":{}});gate(False,"workbench menu anchors omitted")
        reset();save("common/vendor.js",'const decoy='+json.dumps(base));gate(False,"unbound URL text not accepted")
        for rogue in ["https://api.fixture.invalid/api/v1","https://stage.corpdomain.net/api/v1","https://other.company.net/api/v1","http://127.0.0.1:8080/api/v1"]:
            reset();save("extra.js","const retiredEndpoint="+json.dumps(rogue))
            gate(False,"secondary test/unapproved API bundled beside approved initializer");(app/"extra.js").unlink()
        reset();save("app.js","App({different:true});");assert gate(True,"new candidate hash")!=approved
        gate(False,"tampered candidate cannot reuse receipt",phase="upload",approved_receipt=receipt)
        print(count,"single-app release gate cases passed; synthetic only, no release")
if __name__=="__main__":main()
