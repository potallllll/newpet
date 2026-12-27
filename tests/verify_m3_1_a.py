"""M3.1-A staff catalog + inventory: contract-checked HTTP, real SQL, then actual staff Vue.

Run from a clean checkout after building backend and installing npm:
python -B tests/verify_m3_1_a.py --java <path-to-java-21>
Each phase starts and removes its own isolated MySQL/Redis fixture.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator, FormatChecker
from verify_k2 import main, ROOT, SPEC, OPS as API

C, P, I = "/staff/product-categories", "/staff/products", "/staff/stock-intakes"
CUT = {"listStoreProductCategories", "createStoreProductCategory", "editStoreProductCategory",
       "removeStoreProductCategory", "listStaffProducts", "createStoreProduct", "updateStoreProduct",
       "deleteUnusedProduct", "listStockIntakes", "startStockIntake", "getStockIntake", "postStockIntake"}
ABSENT = "99999999999"


def exercise(base, sql):
    seen = set()
    def send(op, method, path, *, who=None, body=None, key=None, etag=None, allow=(200,)):
        """allow carries exact accepted outcomes, also for a nondeterministic two-actor race."""
        headers = {"Content-Type": "application/json", "X-Miniapp-Client": "customer" if op in {"exchangeWeChat","verifyWeChatPhone","switchSessionContext","registerOwnerStore","acceptStaffInvitation","previewStaffInvitation"} else "staff"}
        if who is not None:
            headers["Authorization"] = "Bearer " + who
        if key is not None:
            headers["Idempotency-Key"] = "m31-local-" + key
        if etag is not None:
            headers["If-Match"] = '"' + str(etag) + '"'
        req = Request(base + path, method=method, headers=headers, data=None if body is None
                      else json.dumps(body, ensure_ascii=False).encode("utf-8"))
        try:
            resp = urlopen(req, timeout=20)
        except HTTPError as e:
            resp = e
        with resp:
            status, data = resp.status, resp.read()
            assert resp.headers.get("X-Request-ID") and "no-store" in resp.headers.get("Cache-Control",""), op
            if status == 204:
                assert 204 in allow and data == b"", (op, status, allow)
                seen.add(op)
                return status, None
            packet = json.loads(data)
            outcome = status if status < 400 else (status, packet.get("code"))
            assert outcome in allow, (op, outcome, allow, packet, body)
            assert resp.headers["X-Request-ID"] == packet["request_id"], (op, status)
            if status >= 400:
                assert resp.headers.get_content_type() == "application/problem+json"
                schema = SPEC["components"]["schemas"]["Problem"]
            else:
                schema = API[op]["responses"][str(status)]["content"]["application/json"]["schema"]
                seen.add(op)
            Draft202012Validator({"components": SPEC["components"], **schema},
                                 format_checker=FormatChecker()).validate(packet)
            return status, packet if status >= 400 else packet["data"]

    def login(user):
        _, auth = send("exchangeWeChat", "POST", "/auth/wechat/exchange", body={"wx_login_code": "local-" + user})
        if auth["state"] == "wechat_authenticated":
            _, auth = send("verifyWeChatPhone", "POST", "/auth/wechat/phone", who=auth["access_token"],
                           body={"wx_phone_code": "local-" + user + "-phone"})
        if auth["context"]["staff_context"]:
            _,auth=send("switchSessionContext","POST","/auth/session/switch",who=auth["access_token"],body={"target_context":"staff"})
        return auth["access_token"]

    owner = login("owner")
    other = login("founder")
    # registerOwnerStore must initialize the fallback within its own transaction, not on first GET.
    _, registered = send("registerOwnerStore", "POST", "/owner/store", who=other, key="other-shop",
                         body={"store_name": "M31 other shop", "store_address": "Fixture"}, allow=(201,))
    store2 = int(registered["store_id"])
    assert sql(f"SELECT COUNT(*) FROM product_category WHERE store_id={store2} AND product_category_is_fallback=1") == "1"
    other = login("founder")
    member = login("join")
    _, inv = send("createStaffInvitation", "POST", "/owner/staff-invitations", who=owner,
                  key="invite-member", allow=(201,))
    send("acceptStaffInvitation", "POST", "/staff-invitations/accept", who=member, key="join-member",
         body={"invite_token": inv["invite_token"], "staff_display_name": "stock clerk"})
    member = login("join")
    _, me = send("getSessionContext", "GET", "/auth/session", who=member)
    assert me["staff_context"]["role_key"] != "merchant_owner" and me["staff_context"]["store_id"] == "910001"

    def api(op, method, path, *, who=member, **kw):
        return send(op, method, path, who=who, **kw)[1]
    def list_(op, path, *, who=member, **params):
        q = "?" + urlencode(params) if params else ""
        return api(op, "GET", path + q, who=who)
    def categories(who=member):
        return list_("listStoreProductCategories", C, who=who)["items"]
    def cat(name, key, *, who=member, sort=3):
        return api("createStoreProductCategory", "POST", C, who=who, key=key, allow=(201,),
                   body={"product_category_name": name, "product_category_sort_order": sort})
    def delcat(cid, key, **kw):
        return api("removeStoreProductCategory", "DELETE", C + "/" + cid, key=key, **kw)
    def product(name, cid, **more):
        return {"product_category_id":cid, "product_name":name, "sale_price":"23.70", **more}
    def add(body, key, *, who=member):
        return api("createStoreProduct", "POST", P, who=who, key=key, body=body, allow=(201,))
    def lots(*, who=member):
        return list_("listStockIntakes", I, who=who)["items"]
    def newlot(key, **kw):
        return api("startStockIntake", "POST", I, body={"stock_intake_method":"manual"}, key=key,
                   allow=(201,), **kw)
    def getlot(id_, **kw):
        return api("getStockIntake","GET",I+"/"+id_,**kw)
    def lotpost(id_, version, lines, key, **kw):
        return api("postStockIntake","POST",I+"/"+id_+"/post", key=key,
                   body={"stock_intake_row_version":version,"items":lines}, **kw)
    def fetch(name, sku, **args):
        return next(p for p in list_("listStaffProducts", P, q=name, **args)["items"] if p["sku_id"] == sku)
    def qty(p):
        return (p["on_hand_inventory_qty"],p["reserved_inventory_qty"],
                p["available_inventory_qty"],p["inventory_status"])
    def counts(lot_id):
        return sql(f"""SELECT (SELECT COUNT(*) FROM stock_intake_item WHERE stock_intake_id={int(lot_id)}),
          (SELECT COUNT(*) FROM inventory_movement WHERE fact_type='intake' AND fact_id={int(lot_id)}),
          (SELECT CONCAT(intake_status,':',stock_intake_row_version) FROM stock_intake WHERE stock_intake_id={int(lot_id)})""")
    def line(sku, number, **fields):
        return {"sku_id":sku, "stock_intake_quantity":number, **fields}
    def parallel(funcs):
        ready = Barrier(len(funcs))
        def race(fn):
            ready.wait(timeout=10)
            return fn()
        with ThreadPoolExecutor(len(funcs)) as pool:
            return list(pool.map(race,funcs))
    def same_problem(a,b):
        return {k:v for k,v in a.items() if k != "request_id"} == {k:v for k,v in b.items() if k != "request_id"}

    # Model an *old* store with no default row. GET must not mutate, even if the seed starts shipping defaults.
    sql("DELETE FROM product_category WHERE store_id=910001 AND product_category_is_fallback=1")
    before_audit=sql("SELECT COUNT(*) FROM audit_log")
    assert categories() == []
    assert before_audit==sql("SELECT COUNT(*) FROM audit_log")
    assert sql("SELECT COUNT(*) FROM product_category WHERE store_id=910001")=="0"
    backfill = (ROOT/"scripts/backfill_product_fallback.sql").read_text(encoding="utf-8-sig")
    for _ in range(2):
        assert sql(backfill).splitlines()[-1]=="0"
        assert sql("SELECT COUNT(*) FROM product_category WHERE store_id=910001 AND product_category_is_fallback=1")=="1"
    ordinary=cat("Dry", "dry-category"); cid=ordinary["product_category_id"]
    fallback=next(x for x in categories() if x["product_category_is_fallback"])
    assert fallback["product_category_name"]=="其他"
    cbody={"product_category_name":"Dry food","product_category_sort_order":21}
    assert api("editStoreProductCategory","PUT",C+"/"+cid,key="rename-category",body=cbody)["product_category_name"]=="Dry food"
    page=list_("listStoreProductCategories",C,limit=1)
    assert len(page["items"])==1 and page["next_cursor"]
    nxt=list_("listStoreProductCategories",C,limit=1,cursor=page["next_cursor"])
    assert page["items"][0]["product_category_id"]!=nxt["items"][0]["product_category_id"]
    fb=fallback["product_category_id"]
    api("editStoreProductCategory","PUT",C+"/"+fb,key="edit-fallback",body=cbody,allow=((409,"STATE_CONFLICT"),))
    delcat(fb,"delete-fallback",allow=((409,"STATE_CONFLICT"),))
    # Equal sorting keys must use *numeric* IDs for both ORDER BY and the next-page cursor.
    sql("""INSERT INTO product_category(product_category_id,store_id,product_category_name,product_category_sort_order)
        VALUES (9,910001,'Tie 9',-1000),(10,910001,'Tie 10',-1000),(11,910001,'Tie 11',-1000)""")
    def snapshot():
        return (sql("SELECT product_category_id,product_category_name,product_category_sort_order,"
                    "product_category_is_fallback FROM product_category ORDER BY product_category_id"),
                sql("SELECT COUNT(*) FROM audit_log"))
    unchanged=snapshot()
    anchor=None; walked=[]
    for _ in range(3):
        page=list_("listStoreProductCategories",C,limit=1,**({"cursor":anchor} if anchor else {}))
        walked.append(page["items"][0]["product_category_id"]);anchor=page["next_cursor"]
    assert walked==["9","10","11"],walked
    assert snapshot()==unchanged,"A populated GET must be side-effect free"
    foreign_cat=cat("Foreign","foreign-category",who=other)["product_category_id"]

    b=product("M31 freeze dried",cid,sku_spec_values={"label":"500g/冻干桶"},product_description=None)
    first=add(b,"first-product"); sku=first["sku_id"]
    assert first["row_version"]=="1" and qty(first)==(0,0,0,"out_of_stock")
    assert first==add(b,"first-product")
    assert fetch("M31 freeze",sku)["sku_spec_values"]==b["sku_spec_values"]
    absent=add(product("M31 no spec",cid,sku_spec_values=None, product_description=None),"empty-product")
    assert fetch("M31 no spec",absent["sku_id"])["sku_spec_values"] is None and absent["product_description"] is None
    catbar=add(product("M31 cat treat",cid),"cat-treat")
    assert catbar["sku_spec_values"] is None
    cat_sku=catbar["sku_id"]
    home_page=list_("listStaffProducts",P,limit=1,product_enabled="true")
    assert len(home_page["items"])==1 and home_page["next_cursor"]
    nextpage=list_("listStaffProducts",P,limit=1,product_enabled="true",cursor=home_page["next_cursor"])
    assert home_page["items"][0]["sku_id"]!=nextpage["items"][0]["sku_id"]
    api("createStoreProduct","POST",P,key="explicit-null",body={**b,"product_enabled":None},
        allow=((400,"INVALID_REQUEST"),))
    print("PASS active clerk catalog, read-only empty/populated GET, numeric 9/10/11 pagination, atomic new-store fallback and twice-applied backfill",flush=True)

    def manual_start_count(): return sql("SELECT COUNT(*) FROM stock_intake")
    n=manual_start_count()
    api("startStockIntake","POST",I,key="ai-unavailable",body={"stock_intake_method":"ai_photo"},
        allow=((503,"DEPENDENCY_UNAVAILABLE"),))
    assert manual_start_count()==n
    draft=newlot("single-lot"); id_=draft["stock_intake_id"]
    assert draft["stock_intake_method"]=="manual" and draft["stock_intake_status"]=="editing"
    assert draft["items"]==[] and draft["stock_intake_row_version"]=="1"
    assert getlot(id_)==draft and all(x["stock_intake_id"]!=id_ for x in lots())
    assert counts(id_)=="0\t0\tediting:1" and qty(fetch("M31 freeze",sku))==(0,0,0,"out_of_stock")
    one=[line(sku,10,purchase_unit_price="9.70")]
    posted=lotpost(id_,"1",one,"single-post")
    assert posted["stock_intake_status"]=="posted" and posted["stock_intake_posted_at"] and posted["stock_intake_row_version"]=="2"
    assert posted["items"]==one and getlot(id_)==posted
    assert lotpost(id_,"1",one,"single-post")==posted
    lotpost(id_,"1",[line(sku,11)],"single-post",allow=((409,"IDEMPOTENCY_CONFLICT"),))
    assert any(x["stock_intake_id"]==id_ for x in lots())
    assert counts(id_)=="1\t1\tposted:2"
    assert sql(f"SELECT on_hand_before,on_hand_delta,on_hand_after,reserved_delta FROM inventory_movement "
               f"WHERE store_id=910001 AND sku_id={int(sku)} AND fact_type='intake' AND fact_id={int(id_)}")=="0\t10\t10\t0"
    assert sql(f"SELECT stock_intake_confirmed_by_staff_id FROM stock_intake WHERE stock_intake_id={int(id_)}")==me["staff_context"]["staff_id"]
    assert sql(f"SELECT COUNT(*) FROM audit_log WHERE store_id=910001 AND object_id='{int(id_)}' "
               "AND object_type='stock_intake' AND action_key='stock_intake.post'")=="1"
    current=fetch("M31 freeze",sku)
    assert qty(current)==(10,0,10,"available") and current["sale_price"]=="23.70"
    edit={**b,"row_version":current["row_version"],"sku_spec_values":{"label":"1kg/桶"},"product_enabled":False}
    changed=api("updateStoreProduct","PUT",P+"/"+sku,key="change-spec",body=edit)
    assert qty(changed)[:3]==(10,0,10) and changed["sku_spec_values"]=={"label":"1kg/桶"}
    assert fetch("M31 freeze",sku,product_enabled="false")==changed
    # Frozen SkuSpec counts code points; spaces flanking non-whitespace and all 128 characters survive.
    full=" "+("🐾"*126)+" "
    edge=add(product("M31 exact spec",cid,sku_spec_values={"label":full}),"spec-128")
    assert fetch("M31 exact spec",edge["sku_id"])["sku_spec_values"]=={"label":full}
    assert api("updateStoreProduct","PUT",P+"/"+edge["sku_id"],key="omit-spec-noop",body={
        **product("M31 exact spec",cid),"row_version":edge["row_version"]})==edge
    preserved=api("updateStoreProduct","PUT",P+"/"+edge["sku_id"],key="omit-spec-price",body={
        **product("M31 exact spec",cid,sale_price="29.00"),"row_version":edge["row_version"]})
    assert preserved["sale_price"]=="29.00" and preserved["sku_spec_values"]=={"label":full}
    assert fetch("M31 exact spec",edge["sku_id"])["sku_spec_values"]=={"label":full}
    assert sql(f"SELECT CHAR_LENGTH(spec_label) FROM product_sku WHERE sku_id={int(edge['sku_id'])}")=="128"
    cleared=api("updateStoreProduct","PUT",P+"/"+edge["sku_id"],key="clear-spec",body={
        **product("M31 exact spec",cid,sale_price="29.00",sku_spec_values=None),"row_version":preserved["row_version"]})
    assert cleared["sku_spec_values"] is None and fetch("M31 exact spec",edge["sku_id"])["sku_spec_values"] is None
    assert sql(f"SELECT CHAR_LENGTH(spec_label) FROM product_sku WHERE sku_id={int(edge['sku_id'])}")=="0"
    print("PASS 128-character SKU spec: omitted on edit preserves it; explicit null clears it",flush=True)

    asset=sql("""
INSERT INTO private_media(scope_kind,scope_id,store_id,uploaded_by_user_id,uploaded_by_staff_id,upload_appid,
 media_purpose,object_key,media_state,declared_mime,declared_size,object_version,verified_sha256,issued_at,upload_expires_at,verified_at)
VALUES('store',910001,910001,910002,910001,'YOUR_UNIFIED_APPID','product_image','m31-review-revoked-product','verified',
 'image/jpeg',10,'v1',UNHEX(SHA2('m31-revocation-control',256)),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 10 MINUTE,UTC_TIMESTAMP(3));
SELECT LAST_INSERT_ID();
""")
    image_name="M31 revoked image"
    imaged=add(product(image_name,cid,product_image_refs=[asset]),"image-product",who=owner)
    image_sku=imaged["sku_id"]
    image_path=P+"/"+image_sku
    image_body={**product(image_name,cid,product_image_refs=[asset]),"row_version":imaged["row_version"]}
    assert imaged["product_image_refs"]==[asset]
    assert api("updateStoreProduct","PUT",image_path,who=owner,key="valid-image-noop",body=image_body)==imaged
    sql(f"UPDATE private_media SET media_state='revoked',revoked_at=UTC_TIMESTAMP(3) WHERE private_media_id={int(asset)}")
    api("updateStoreProduct","PUT",image_path,who=owner,key="revoked-explicit",body=image_body,allow=((404,"NOT_FOUND"),))
    hidden=fetch(image_name,image_sku)
    assert hidden["row_version"]==imaged["row_version"] and hidden["product_image_refs"]==[]
    edited=api("updateStoreProduct","PUT",image_path,who=owner,key="revoked-omitted",body={
        **product(image_name,cid,sale_price="25.99"),"row_version":imaged["row_version"]})
    assert edited["sale_price"]=="25.99" and edited["product_image_refs"]==[]
    assert sql(f"SELECT JSON_LENGTH(product_detail,'$.product_image_refs') FROM product_sku WHERE sku_id={int(image_sku)}")=="1"
    removed=api("updateStoreProduct","PUT",image_path,who=owner,key="revoked-cleared",body={
        **product(image_name,cid,sale_price="25.99",product_image_refs=[]),"row_version":edited["row_version"]})
    assert removed["product_image_refs"]==[]
    assert sql(f"SELECT JSON_LENGTH(product_detail,'$.product_image_refs') FROM product_sku WHERE sku_id={int(image_sku)}")=="0"
    assert sql(f"SELECT COUNT(*) FROM private_media_attachment WHERE private_media_id={int(asset)} AND detached_at IS NULL")=="0"
    print("PASS revoked product image: explicit reference 404, omission permits edit, explicit empty array clears",flush=True)
    api("updateStoreProduct","PUT",P+"/"+sku,key="stale-product",body=edit,allow=((409,"VERSION_CONFLICT"),))
    noop={**edit,"row_version":changed["row_version"]}
    assert api("updateStoreProduct","PUT",P+"/"+sku,key="noop-edit",body=noop)==changed
    restored=api("updateStoreProduct","PUT",P+"/"+sku,key="enable-product",body={**noop,"product_enabled":True})
    assert restored["product_enabled"]
    assert api("updateStoreProduct","PUT",P+"/"+sku,key="noop-edit",body=noop)==changed
    extra=add(product("M31 disposable",cid),"remove-product")
    remove=P+"/"+extra["sku_id"]
    api("deleteUnusedProduct","DELETE",remove,key="wrong-etag",etag="9000",allow=((409,"VERSION_CONFLICT"),))
    for _ in range(2):
        api("deleteUnusedProduct","DELETE",remove,key="delete-unused",etag=extra["row_version"],allow=(204,))
    assert sql(f"SELECT COUNT(*) FROM product_sku WHERE sku_id={int(extra['sku_id'])}")=="0"
    api("deleteUnusedProduct","DELETE",P+"/"+sku,key="history-delete",etag=restored["row_version"],allow=((409,"STATE_CONFLICT"),))
    print("PASS single SKU 0 -> draft 0 -> posted 10 and replay; running ledger, nullable spec, edit round trip, If-Match deletion",flush=True)

    multi=newlot("three-line"); mid=multi["stock_intake_id"]
    rows=[line(sku,4),line(sku,6,purchase_unit_price="1.50"),line(cat_sku,3)]
    payload={"stock_intake_row_version":"1","items":rows}
    def same_lot(key):
        return send("postStockIntake","POST",I+"/"+mid+"/post",who=member,key=key,body=payload,
                    allow=(200,(409,"STATE_CONFLICT"),(409,"VERSION_CONFLICT")))
    answers=parallel([lambda:same_lot("device-one"),lambda:same_lot("device-two")])
    assert sorted(x[0] for x in answers)==[200,409] and getlot(mid)["items"]==rows
    assert counts(mid)=="3\t3\tposted:2"
    assert qty(fetch("M31 freeze",sku))==(20,0,20,"available") and qty(fetch("M31 cat treat",cat_sku))==(3,0,3,"available")
    movement=sql(f"""SELECT sku_id,fact_sequence,on_hand_before,on_hand_delta,on_hand_after,reserved_delta
        FROM inventory_movement WHERE store_id=910001 AND fact_type='intake' AND fact_id={int(mid)}
        ORDER BY fact_sequence""").splitlines()
    facts=[row.split("\t") for row in movement]
    assert len({f[1] for f in facts})==3 and [(r[0],*map(int,r[2:])) for r in facts]==[
        (sku,10,4,14,0),(sku,14,6,20,0),(cat_sku,0,3,3,0)],facts
    timestamps=sql(f"""SELECT COUNT(*), SUM(m.occurred_at=h.stock_intake_posted_at
      AND m.recorded_at=h.stock_intake_posted_at)
FROM stock_intake h JOIN inventory_movement m
  ON m.store_id=h.store_id AND m.fact_id=h.stock_intake_id AND m.fact_type='intake'
WHERE h.store_id=910001 AND h.stock_intake_id={int(mid)}""")
    assert timestamps=="3\t3",timestamps
    print("PASS intake header and all three movements share one millisecond server timestamp",flush=True)
    print("PASS concurrent two-device POST: 1 success / 1 conflict; same-SKU 4+6, other SKU 3, three chained movements",flush=True)
    # A new product in a line is created atomically along with its first movement, no pre-existing SKU needed.
    created_line={"new_product":product("M31 onsite",cid,sku_spec_values={"label":"120g"}),"stock_intake_quantity":2}
    pack=newlot("onsite"); result=lotpost(pack["stock_intake_id"],"1",[created_line],"onsite-post")
    observed=counts(pack["stock_intake_id"])
    assert result["stock_intake_status"]=="posted" and observed=="1\t1\tposted:2",(result["stock_intake_status"],observed)
    onboarded=list_("listStaffProducts",P,q="M31 onsite")["items"]
    assert len(onboarded)==1 and qty(onboarded[0])==(2,0,2,"available") and onboarded[0]["sku_spec_values"]=={"label":"120g"}

    foreign=add(product("M31 foreign",foreign_cat),"foreign-product",who=other)["sku_id"]
    farlot=newlot("foreign-lot",who=other)["stock_intake_id"]
    missing=((404,"NOT_FOUND"),)
    for i,(path,unowned,op,m,body,opts) in enumerate([
        (C,foreign_cat,"editStoreProductCategory","PUT",cbody,{}),
        (C,foreign_cat,"removeStoreProductCategory","DELETE",None,{}),
        (P,foreign,"updateStoreProduct","PUT",{**b,"row_version":"1"},{}),
        (P,foreign,"deleteUnusedProduct","DELETE",None,{"etag":"1"}),
        (I,farlot,"getStockIntake","GET",None,{}),
        (I,farlot,"postStockIntake","POST",payload,{}),
    ]):
        suffix="/post" if op=="postStockIntake" else ""
        def probe(ident):
            return api(op,m,path+"/"+ident+suffix,body=body,key=f"scope-{i}-{ident}" if m!="GET" else None,allow=missing,**opts)
        assert same_problem(probe(unowned),probe(ABSENT)),op
    assert all(x["sku_id"]!=foreign for x in list_("listStaffProducts",P)["items"])

    failing=newlot("rollback"); fid=failing["stock_intake_id"]
    rollback_new={"new_product":product("M31 rollback-only",cid),"stock_intake_quantity":1}
    before=(counts(fid),qty(fetch("M31 freeze",sku)),sql("SELECT COUNT(*) FROM product_sku"))
    for i,(extra,version,outcome) in enumerate([
        (line(foreign,1),"1",missing),(line(ABSENT,1),"1",missing),
        (line(sku,0),"1",((400,"INVALID_REQUEST"),)),
        ({"new_product":product("bad",foreign_cat),"stock_intake_quantity":1},"1",missing),
        (line(sku,1),"78",((409,"VERSION_CONFLICT"),)),
    ]):
        lotpost(fid,version,[line(sku,1),rollback_new,extra],f"rollback-{i}",allow=outcome)
        after=(counts(fid),qty(fetch("M31 freeze",sku)),sql("SELECT COUNT(*) FROM product_sku"))
        assert before==after and getlot(fid)["stock_intake_status"]=="editing"
    # A history reference, even when the current balance is zero, blocks hard delete.
    sql(f"UPDATE product_sku SET on_hand_inventory_qty=0,row_version=row_version+1 WHERE sku_id={int(cat_sku)}")
    now=fetch("M31 cat treat",cat_sku)
    api("deleteUnusedProduct","DELETE",P+"/"+cat_sku,key="history-not-quantity",etag=now["row_version"],allow=((409,"STATE_CONFLICT"),))
    print("PASS foreign objects and nonexistent IDs indistinguishable, failed posting rolls back every line/new SKU, history prevents delete",flush=True)

    # Dates in the history list are Shanghai *calendar days*, not 15 rolling UTC dates.
    def set_age(id_, days, time):
        sql(f"UPDATE stock_intake SET stock_intake_posted_at=CONVERT_TZ(TIMESTAMP("
            f"DATE(CONVERT_TZ(UTC_TIMESTAMP(),'+00:00','+08:00'))-INTERVAL {days} DAY,'{time}'),"
            f"'+08:00','+00:00') WHERE stock_intake_id={int(id_)}")
    set_age(id_,14,"00:00:01")
    set_age(mid,15,"23:59:59")
    def ids(page): return {x["stock_intake_id"] for x in page["items"]}
    in_window=ids(list_("listStockIntakes",I))
    assert id_ in in_window and mid not in in_window and fid not in in_window
    assert getlot(mid)["stock_intake_status"]=="posted"
    q1=list_("listStockIntakes",I,limit=1)
    assert q1["next_cursor"] and len(q1["items"])==1
    assert ids(q1).isdisjoint(ids(list_("listStockIntakes",I,limit=1,cursor=q1["next_cursor"])))
    removing=cat("Transient category","race-parent")["product_category_id"]
    attached=add(product("M31 migrates",removing),"race-existing")
    results=parallel([
        lambda:send("removeStoreProductCategory","DELETE",C+"/"+removing,who=member,key="race-delete",allow=(204,)),
        lambda:send("createStoreProduct","POST",P,who=owner,key="race-create",body=product("M31 racing",removing),
                    allow=(201,(404,"NOT_FOUND"),(409,"STATE_CONFLICT")))])
    assert results[0][0]==204 and fetch("M31 migrates",attached["sku_id"])["product_category_id"]==fb
    if results[1][0]==201:
        assert fetch("M31 racing",results[1][1]["sku_id"])["product_category_id"]==fb
    assert sql(f"SELECT COUNT(*) FROM product_sku WHERE product_category_id={int(removing)}")=="0"
    assert sql("SELECT COUNT(*) FROM product_sku p LEFT JOIN product_category c "
               "ON (c.store_id,c.product_category_id)=(p.store_id,p.product_category_id) "
               "WHERE c.product_category_id IS NULL")=="0"
    assert CUT<=seen,CUT-seen
    print("PASS category-delete/create race, 15 Shanghai calendar dates with old detail preserved; 12/12 contract-valid success responses",flush=True)


if __name__ == "__main__":
    main(exercise,None)
    # Independent database/Redis buckets for real Vue interactions and synthetic sessions.
    main(lambda base, sql: sql((ROOT/"scripts/backfill_product_fallback.sql").read_text(encoding="utf-8-sig")),
         "verify_m3_1_a_clients.cjs")
