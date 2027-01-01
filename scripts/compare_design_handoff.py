"""Read-only preflight against an exact old design ZIP and the accepted main.
Uses the catalog as evidence (not the old prototype JS as business logic).
Outputs CSV/JSON only; does not extract or execute any archive contents.
"""
from pathlib import Path
import argparse,csv,hashlib,io,json,re,subprocess,zipfile
from collections import Counter,defaultdict

ROOT=Path(__file__).resolve().parents[1]
BASE="1cad5a4631c63a876a7d50f3c71df3ef851c03c8"
HANDOFF_SHA="c21025aa5e1733861354ab53a6f54bdd13f89fb2bf73072846baefb3b5aae8db"
RETIRED={"C-BOARDING-03","C-BOARDING-04","C-BOARDING-05"}

def git(*args):return subprocess.check_output(["git",*args],cwd=ROOT)
def source(path):return git("show",BASE+":"+path).decode("utf8")
def dump(folder,name,keys,rows):
    stream=io.StringIO(newline="")
    wr=csv.writer(stream,lineterminator="\n");wr.writerow(keys);wr.writerows(rows)
    (folder/name).write_bytes(("\ufeff"+stream.getvalue()).encode("utf8"))
def current_path(old):
    if old=="apps/staff-miniapp/src/App.vue":return "apps/miniapp/src/App.vue"
    if old.startswith("apps/customer-miniapp/"):return old.replace("apps/customer-miniapp/","apps/miniapp/")
    if old.startswith("apps/staff-miniapp/"):
        if old.endswith(("/K2Login.vue","/MessageCenter.vue")):return "apps/miniapp/src/components/"+old.rsplit("/",1)[1]
        return old.replace("apps/staff-miniapp/src/","apps/miniapp/src/workbench/")
    raise ValueError("unknown old Vue path")
def joined(s):return ";".join(dict.fromkeys(s))
def readers(scope):
    if isinstance(scope,list):return set(scope)
    return {i.strip() for i in str(scope).replace("|",",").split(",") if i.strip()}

def run(archive,out):
    expected_head=git("rev-parse",BASE+"^{commit}").decode().strip()
    assert expected_head==BASE
    assert hashlib.sha256(archive.read_bytes()).hexdigest()==HANDOFF_SHA,"Wrong original handoff"
    with zipfile.ZipFile(archive) as z:raw=z.read("output/catalog.json")
    cat=json.loads(raw)
    assert cat["source"].startswith("24089bc") and cat["candidate"].startswith("c6e2b0e")
    assert len(cat["views"])==185 and len(cat["vue"])==28 and len(cat["ops"])==147
    assert len(cat["ids"])==86 and len(cat["proto"])==28
    view={v[2]:v for v in cat["views"]}; assert len(view)==185
    types=Counter(v[5] for v in view.values());assert types["提案"]==46 and types["门禁"]==7
    retired={i[0] for i in cat["ids"] if not i[4] and "retired" in i[1].lower()}
    assert retired==RETIRED
    orig_view_files=defaultdict(list); srcfiles=defaultdict(list); man=defaultdict(list); prot=defaultdict(list)
    for a in cat["ids"]:
        for vid in a[4]:assert vid in view;man[vid].append(a[0])
    for a in cat["proto"]:
        for vid in a[4]:assert vid in view;prot[vid].append(a[0])
    compound="docs/execution/complete-ui/"
    dest=ROOT/compound; out.mkdir(parents=True,exist_ok=True)
    curated={row[0]:row for row in list(csv.reader((dest/"design-sample-map.csv").read_text("utf-8-sig").splitlines()))[1:]}
    assert set(curated)==set(view)
    vm=[]
    for old,n,ids,concept,comment in cat["vue"]:
        cur=current_path(old);accepted=source(cur);work=(ROOT/cur).read_text(encoding="utf8");assert accepted and work
        for vid in ids:assert vid in view;orig_view_files[vid].append(old);srcfiles[vid].append(cur)
        kind="双入口汇聚到同一份" if old.endswith(("/App.vue","/K2Login.vue","/MessageCenter.vue")) else ("原店员入口归入工作台分包" if old.startswith("apps/staff") else "原顾客入口归入统一主包")
        vm.append([old,n,cur,kind,git("rev-parse",BASE+":"+cur).decode().strip(),git("hash-object",str(ROOT/cur)).decode().strip(),joined(ids),concept,comment,"controls.csv 与双编译；外置模板按共享文件核对"])
    cur_extra=set(git("ls-tree","-r","--name-only",BASE,"apps/miniapp/src").decode().splitlines())
    cur_extra={p for p in cur_extra if p.endswith(".vue")}-{r[2] for r in vm}
    assert cur_extra=={"apps/miniapp/src/workbench/pages/entry/index.vue"}
    for cur in sorted(cur_extra):
        vm.append(["（旧包无独立位置）","",cur,"单 AppID 新增统一入职/开店入口",git("rev-parse",BASE+":"+cur).decode().strip(),git("hash-object",str(ROOT/cur)).decode().strip(),"ST11;ST12;ST13","顾客会话 → 门店身份","不是旧店员端直接登录","single-appid-states.csv、verify_m2_1.log"])
        for vid in ["ST11","ST12","ST13"]:srcfiles[vid].append(cur)
    dump(out,"vue-route-diff.csv",["原合成候选 Vue（catalog.vue）","旧候选记录行数","现行完整路径","变更归类","1cad 基线 git blob","本 UI git blob","原样本","设计组件","原文实施意见","本次证据类型"],vm)
    openapi=json.loads(source("contracts/openapi.batch-a.json"))
    matrix={r["operation_id"]:r for r in csv.DictReader(io.StringIO(source("contracts/authorization-matrix.csv")))}
    repoops={z["operationId"]:(m.upper(),p,z) for p,obj in openapi["paths"].items() for m,z in obj.items() if isinstance(z,dict) and "operationId" in z}
    assert set(matrix)==set(repoops)
    oldops={row[1]:row for row in cat["ops"]};assert len(oldops)==147
    added=set(repoops)-set(oldops);removed=set(oldops)-set(repoops);assert added=={"switchSessionContext","cancelWeChatRebind"} and not removed
    by_index={x[0]:x for x in oldops.values()};oprows=[];changed_aud={};changed_path={}
    authnames={"exchangeWeChat","verifyWeChatPhone","confirmWeChatRebind","getSessionContext","logoutSession"}
    for op in dict.fromkeys([*oldops,*repoops]):
        old=oldops.get(op);m,p,z=repoops[op];mat=matrix[op];acc=z["x-access"]
        assert m==mat["method"] and mat["path"]==p
        typ=[]
        if not old:typ.append("新增单 AppID 正式契约")
        else:
            if (old[2],old[3])!=(m,p):changed_path[op]=[old[3],p];typ.append("方法或路径变更")
            if readers(old[5])!=readers(acc["audience"]):changed_aud[op]=[old[5],acc["audience"]];typ.append("调用身份口径差异")
            if str(old[7])!=str(mat["idempotency"]):typ.append("幂等记录差异")
            if str(old[8])!=str(mat["version"]):typ.append("版本字段记录差异")
            if op in authnames:typ.append("相同路径的凭证/状态契约变更")
            if not typ:typ.append("保留方法和路径；沿用现有后端")
        opr=[old[0] if old else "",op,old[2] if old else "",old[3] if old else "",old[4] if old else "",old[5] if old else "",old[6] if old else "",old[7] if old else "",old[8] if old else "",joined(old[9]) if old else "",m,p,joined(acc["audience"]),mat["policy"],mat["object_scope"],mat["registered_permission_key"],mat["idempotency"],mat["version"],mat["gate"],joined(typ),"contracts/openapi.batch-a.json + contracts/authorization-matrix.csv；历史核验列不是新版调用结果"]
        oprows.append(opr)
    dump(out,"ops-diff.csv",["旧序号","operationId","旧方法","旧路径","旧分组","旧调用身份","旧隔离说明","旧幂等","旧版本","旧样本","现方法","现路径","现调用身份","现策略","现对象范围","正式权限键","现幂等","现版本","现门禁标识","差量分类","证据来源"],oprows)
    blueprint=source("docs/03i-customer-screen-blueprint.md").splitlines()
    def current_anchor(aid):
        return ";".join(str(n) for n,line in enumerate(blueprint,1) if re.search(r"(?<![A-Z0-9-])"+re.escape(aid)+r"(?![A-Z0-9-])",line)) or "当前03i无此编号"
    anchorrows=[]
    for aid,title,doc,line,ids,route,goal,residual in cat["ids"]:
        retired=aid in RETIRED
        typ="退役：禁止实施，不计有效分母" if retired else "有效设计锚点；不是验收通过声称"
        modes=joined(view[vid][5] for vid in ids)
        anchorrows.append([aid,title,doc,line,current_anchor(aid),joined(ids),modes,route,goal,residual,typ,joined(f for v in ids for f in srcfiles[v]),joined(by_index[i][1] for v in ids for i in view[v][7]),"无页面、无操作、无执行" if retired else "以所列样本的现行角色和门禁为准；参考 sample-crosswalk.csv"])
    dump(out,"anchor-diff.csv",["原 03i §14.1 锚点","原名称","原关联文档","原 catalog 记录行号","现 1cad 的 03i 行号","样本","样本分类","旧路径","设计核对目标","待正式核实事项","有效性","映射现有文件（不代表全量功能已开）","关联现有 operationId","本次实施/验收口径"],anchorrows)
    prows=[]
    for aid,title,show,act,ids,route,goal,tbd in cat["proto"]:
        assert aid not in RETIRED
        prows.append([aid,current_anchor(aid),title,show,act,joined(ids),joined(view[v][5] for v in ids),route,goal,tbd,joined(f for v in ids for f in srcfiles[v]),"原设计联动路径不是测试结果；真实产品仅保留主仓可用路径"])
    dump(out,"prototype-path-diff.csv",["原 03i §15 编号","现 1cad 的 03i 行号","名称","旧原型应展示","旧操作","样本","分类","旧路径","原检查目标","原待验证项","映射当前组件","实施界限"],prows)
    ev={"CU01":"guest / return-customer","CU03":"guest；原照片回归门店记忆","CU07":"guest / phone-unbound / customer-me","CU08":"phone-unbound / phone-permission-denied","CU14":"booking","CU30":"public-catalog","CU35":"customer-me / owner-in-customer","CU36":"customer-me","CU44":"wallet","CU45":"wallet","CU46":"coupons","ST01":"staff-desk","ST03":"staff-business","ST04":"staff-quick","ST05":"staff-me / employee-no-owner-menu","ST14":"staff-customers","ST88":"staff-me / employee-no-owner-menu","ST91":"owner-hours","ST95":"owner-team"}
    cross=[]
    for vid,row in view.items():
        region,k,_,title,group,mode,priority,indices,remark,ref=row;cur=curated[vid]
        oldfiles=orig_view_files[vid];files=srcfiles[vid];operations=[by_index[i][1] for i in indices]
        if region=="w":available="无小程序路径：独立平台，未实施提案"
        elif mode=="提案":available="提案不新增路由/操作；关联文件仅原稿指向"
        elif mode=="门禁":available="仅原有门禁状态，不因设计变为可用"
        elif not files:available="原 catalog.vue 未直接挂接该样本；不据此造独立页"
        else:available=cur[6]
        evidence=("Chromium 同模块实际快照："+ev[vid]+"；不是覆盖本样本所有分支" if vid in ev else "无逐样本真机回执；现有组件见 controls.csv/模块回归" if files and mode not in ("提案","门禁") and region!="w" else "不计作功能通过")
        cross.append([vid,region,title,mode,priority,group,joined(man[vid]),joined(prot[vid]),joined(oldfiles),joined(files),joined(str(i) for i in indices),joined(operations),joined(repoops[i][0]+" "+repoops[i][1] for i in operations),available,cur[10],ref,evidence])
    dump(out,"sample-crosswalk.csv",["样本ID","端","旧样本","旧分类","优先级","分组","原 86 锚点关联","原 28 原型路径关联","原 catalog.vue 文件","基线单端对应文件","原 ops 序号","现 operationId","现方法/契约路径","具体落地分类","差异/门禁","原依据","证据（非全场景验收）"],cross)
    facts={"catalog_sha256":hashlib.sha256(raw).hexdigest(),"design_zip_sha256":HANDOFF_SHA,"catalog_source":cat["source"],"catalog_candidate":cat["candidate"],"compared_main":BASE,"old_vue_rows":28,"mapped_existing_unique_vue":len(set(r[2] for r in vm[:-1])),"new_vue_without_old_path":sorted(cur_extra),"current_vue_files":len(set(r[2] for r in vm)),"old_ops":len(oldops),"current_ops":len(repoops),"removed":sorted(removed),"added":sorted(added),"method_path_changes":changed_path,"audience_differences":changed_aud,"design_sample_count":len(cross),"presentation_counts":dict(types),"active_anchors":86-len(RETIRED),"retired":sorted(RETIRED),"prototype_paths":28,"business_data_or_prototype_JS_copied":False}
    (out/"baseline-diff.json").write_bytes((json.dumps(facts,ensure_ascii=False,indent=2)+"\n").encode())
    print(json.dumps({k:facts[k] for k in ("old_vue_rows","mapped_existing_unique_vue","current_vue_files","old_ops","current_ops","added","removed","active_anchors","retired")},ensure_ascii=False))
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("archive",type=Path);parser.add_argument("--out",type=Path,default=ROOT/"docs/execution/complete-ui")
    args=parser.parse_args();run(args.archive,args.out)
