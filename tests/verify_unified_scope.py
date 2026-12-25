"""Verify the authorized delta against the actual dual-app main, not a hand-built permission list."""
import csv,hashlib,io,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE="7cd5b5b7b3d26ec6577c55974e2193e16dac1c1c"
def original(p):return subprocess.check_output(["git","show",BASE+":"+p],cwd=ROOT)
def check():
    source="contracts/openapi.batch-a.json"
    before=json.loads(original(source));after=json.loads((ROOT/source).read_bytes())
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
    old=rows(original(matrix));new=rows((ROOT/matrix).read_bytes());new.pop("switchSessionContext")
    for op in old:
        if old[op]["path"] in enroll|login:old[op]["audiences"]=new[op]["audiences"]
    assert old==new
    for p in sorted((ROOT/"backend/src/main/resources/db/migration").glob("V00[123]__*.sql")):
        assert original(p.relative_to(ROOT).as_posix())==p.read_bytes(),p.name
    # Every versioned migration must materialize byte-for-byte on a fresh clone
    # (including Windows installations with core.autocrlf=true).
    for migration in sorted((ROOT/"backend/src/main/resources/db/migration").glob("V*__*.sql")):
        relative = migration.relative_to(ROOT).as_posix()
        assert subprocess.check_output(["git","check-attr","text","--",relative],cwd=ROOT,text=True).rstrip().endswith(": text: unset"),relative
        assert migration.read_bytes() == subprocess.check_output(["git","show","HEAD:"+relative],cwd=ROOT),relative
    print("PASS exact baseline: all",len(old),"original operations, 3 frozen SQL files, financial schemas, owner permissions, object guards and idempotency: unchanged outside the six explicitly enumerated identity/onboarding audience edits.")
if __name__=="__main__":check()
