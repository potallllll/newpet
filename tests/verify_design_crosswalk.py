"""Check the coverage labels against the committed main contracts, not the old prototype."""
import csv,json
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DOC=ROOT/"docs/execution/complete-ui"
def rows(name):
    with (DOC/name).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.reader(f))[1:]
facts=json.loads((DOC/"baseline-diff.json").read_text(encoding="utf8"))
assert facts["compared_main"]=="1cad5a4631c63a876a7d50f3c71df3ef851c03c8"
assert facts["catalog_source"]=="24089bc47e028242676eecc4691833e8ac0c0f02"
assert facts["catalog_candidate"]=="c6e2b0ec46a62a1cc55545ce39da2c61e980b88a"
sample=rows("sample-crosswalk.csv");assert len(sample)==185 and len(set(r[0] for r in sample))==185
assert Counter(r[1] for r in sample)=={"c":71,"s":102,"w":12}
assert Counter(r[3] for r in sample)=={"联动":67,"示例":40,"对照":25,"门禁":7,"提案":46}
assert all("提案" in r[13] or "独立平台" in r[13] for r in sample if r[3]=="提案")
assert all("门禁" in r[13] for r in sample if r[3]=="门禁")
anchors=rows("anchor-diff.csv");assert len(anchors)==86
retired={r[0] for r in anchors if r[10].startswith("退役")}
assert retired=={"C-BOARDING-03","C-BOARDING-04","C-BOARDING-05"}
assert all(not r[5] and not r[11] and not r[12] for r in anchors if r[0] in retired)
assert len(rows("prototype-path-diff.csv"))==28 and len(rows("single-appid-states.csv"))==21
vue=rows("vue-route-diff.csv");assert len(vue)==29 and all((ROOT/r[2]).is_file() for r in vue)
assert {r[2] for r in vue}=={str(p.relative_to(ROOT)).replace("\\","/") for p in (ROOT/"apps/miniapp/src").rglob("*.vue")}
assert sum(r[0].startswith("apps/") for r in vue)==28
api=json.loads((ROOT/"contracts/openapi.batch-a.json").read_text(encoding="utf8"))
ops={z["operationId"]:(m.upper(),p) for p,obj in api["paths"].items() for m,z in obj.items() if isinstance(z,dict) and "operationId" in z}
mapped=rows("ops-diff.csv");assert len(mapped)==len(ops)==151 and set(ops)=={r[1] for r in mapped}
assert {r[1] for r in mapped if not r[0]}=={"cancelWeChatRebind","switchSessionContext","enterCustomerMobile","verifyEnteredCustomerMobile"}
for r in mapped:
    assert tuple(r[10:12])==ops[r[1]]
    if r[0]:assert r[2:4]==r[10:12]
assert len(rows("controls.csv"))==583
delta=rows("booking-controls-added.csv")
assert {(r[0],r[3]) for r in delta}=={("BOOK-PET-01","重新加载宠物"),("BOOK-PET-02","添加宠物后继续预约")} and len(delta)==2
print("PASS 185 classified samples, 46 proposal and 7 gated distinct; 86 anchors incl three explicitly retired, 28 original prototypes, 28 old Vue entries, 26 current Vue files, 147 retained methods+paths plus 4 current operations, 21 single-AppID states, 583 mapped native controls/events.")
