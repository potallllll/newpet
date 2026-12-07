"""NewPet M3.1-B acceptance: real contract HTTP, MySQL facts and both Vue miniapps.

Build the backend and npm workspace first. Run:
  python -B tests/verify_m3_1_b.py --java <Java 21 executable>
The scenarios create disposable localhost Compose projects; no production data,
payment provider, WeChat device, or remote service is approached.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from threading import Barrier
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from verify_k2 import ROOT, SPEC, http_client, main

STORE = "910001"
OWN = "/customer/stores/" + STORE
PUBLIC = "/stores/" + STORE + "/products"
ORDERS = "/staff/orders/"
PRODUCT = "/staff/product-orders"
NOW = timezone.utc
ABSENT = "98765432198765"
BATCH = set("""
adjustInventory listPublicProducts getPublicProduct getCart replaceCart submitProductRequest
createCounterProductOrder confirmProductOrder editRequestedProductItems cancelUnsettledProductOrder
recordActualProductReturn confirmWaiver
""".split())
verified = set()
CONFLICT = (409, "STATE_CONFLICT")
VERSION = (409, "VERSION_CONFLICT")
MISSING = (404, "NOT_FOUND")
INVALID = (400, "INVALID_REQUEST")
STOCKOUT = (422, "INVENTORY_UNAVAILABLE")
SCANNER_OFF = {"NEWPET_PRODUCT_EXPIRATION_ENABLED": "false"}
SCANNER_TEST = {"NEWPET_PRODUCT_EXPIRATION_ENABLED": "true",
                "NEWPET_PRODUCT_EXPIRATION_INITIAL_DELAY": "1s",
                "NEWPET_PRODUCT_EXPIRATION_FIXED_DELAY": "350ms"}


def utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def happened(seconds=60):
    return (datetime.now(NOW)-timedelta(seconds=seconds)).isoformat()


def eventually(fn, accept, description, timeout=15):
    deadline = monotonic() + timeout
    last = None
    while monotonic() < deadline:
        last = fn()
        if accept(last):
            return last
        sleep(.08)
    raise AssertionError((description, last))


def race(*jobs):
    ready=Barrier(len(jobs),timeout=12)
    def execute(fn):
        ready.wait()
        return fn()
    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(execute,jobs))


def choice(fn, allowed):
    """A real concurrent HTTP request has either the contract-validated success or a named failure."""
    try:
        return (True, fn())
    except AssertionError as mismatch:
        raw=mismatch.args[0]
        assert isinstance(raw,tuple) and len(raw)==4 and raw[1:3] in allowed, mismatch
        return (False, raw[1:3])


def money(q):
    return f"{Decimal(q):.2f}"


def line(sku, qty):
    return {"sku_id":sku,"requested_quantity":qty}


def order_id(row):
    return row["order"]["order_id"]


def projection(row, state):
    assert row["order"]["customer_visible_status"]==state,row


def problem(packet):
    return {k:v for k,v in packet.items() if k!="request_id"}


class Shop:
    def __init__(self, base, sql):
        self.base, self.sql = base, sql
        self.payment_time = happened()
        self.api = http_client(base, verified)
        self.owner = self.login("staff","owner")
        self.customer = self.login("customer","customer")
        self.public = {"audience":"customer"}
        self.category = sql(f"SELECT CAST(product_category_id AS CHAR) FROM product_category WHERE store_id={STORE} AND product_category_is_fallback")
        if not self.category:
            sql((ROOT/"scripts/backfill_product_fallback.sql").read_text(encoding="utf-8-sig"))
            self.category = sql(f"SELECT CAST(product_category_id AS CHAR) FROM product_category WHERE store_id={STORE} AND product_category_is_fallback")
        assert self.category.isdigit(), self.category

    def login(self,role,name):
        a=self.api("exchangeWeChat","POST","/auth/wechat/exchange",audience=role,body={"wx_login_code":"local-"+name})
        if a["state"]=="mobile_required":
            a=self.api("verifyWeChatPhone","POST","/auth/wechat/phone",audience=role,
                       token=a["challenge_token"],body={"wx_phone_code":"local-"+name+"-phone"})
        assert a["state"]=="authenticated", (role,name,a["state"])
        return {"audience":role,"token":a["access_token"]}

    def get(self, op, path, *, actor=None, failure=None, **kw):
        return self.api(op,"GET",path,**(self.owner if actor is None else actor),
                        **({"want":failure[0],"error":failure[1]} if failure else {}),**kw)

    def write(self,op,path,key,body=None,*,actor=None,method="POST",want=200,failure=None,**kw):
        return self.api(op,method,path,**(self.owner if actor is None else actor),
                        key="m31b-"+key.replace(" ","-"), body=body,want=failure[0] if failure else want,
                        **({"error":failure[1]} if failure else {}),**kw)

    def staff(self,name="join"):
        key="invite-"+name
        auth=self.login("staff",name)
        invite=self.write("createStaffInvitation","/owner/staff-invitations",key,want=201)
        self.write("acceptStaffInvitation","/staff-invitations/accept",key+"-accept",
                   {"invite_token":invite["invite_token"],"staff_display_name":"Fixture "+name},actor=auth)
        auth=self.login("staff",name)
        ctx=self.get("getSessionContext","/auth/session",actor=auth)["staff_context"]
        assert ctx["store_id"]==STORE and ctx["role_key"]!="merchant_owner"
        return auth,ctx["staff_id"]

    def other(self):
        founder=self.login("staff","founder")
        row=self.write("registerOwnerStore","/owner/store","register-other",{"store_name":"Fixture store B","store_address":"Local only"},
                       actor=founder,want=201)
        return row["store_id"],self.login("staff","founder")

    def create_sku(self, tag, quantity=0, *, enabled=True, recommended=False, actor=None, store=STORE):
        cat=self.category if store==STORE else self.sql(f"SELECT product_category_id FROM product_category WHERE store_id={int(store)} AND product_category_is_fallback")
        p=self.write("createStoreProduct","/staff/products","sku-"+tag,{"product_name":"M31B "+tag,
            "product_category_id":cat,"sale_price":"10.00","sku_spec_values":{"label":"500g"},
            "product_description":"Customer-visible test listing","product_enabled":enabled,"is_recommended":recommended},
            actor=actor,want=201)
        assert p["on_hand_inventory_qty"]==p["reserved_inventory_qty"]==0
        assert p["product_id"]!=p["sku_id"],"Fixture must distinguish public product ID from SKU"
        if quantity:
            draft=self.write("startStockIntake","/staff/stock-intakes","intake-"+tag,{"stock_intake_method":"manual"},actor=actor,want=201)
            did=draft["stock_intake_id"]
            self.write("postStockIntake",f"/staff/stock-intakes/{did}/post","post-"+tag,{
                "stock_intake_row_version":draft["stock_intake_row_version"],"items":[{"sku_id":p["sku_id"],"stock_intake_quantity":quantity,
                "purchase_unit_price":"4.20"}]},actor=actor)
        return p

    def stock(self, sku, expected=None):
        row=self.sql(f"""SELECT on_hand_inventory_qty,reserved_inventory_qty,available_inventory_qty
                        FROM product_sku WHERE sku_id={int(sku)}""")
        balance=tuple(map(int,row.split()))
        if expected is not None: assert balance==expected,(sku,balance,expected)
        return balance

    def view_sku(self, sku):
        row=self.get("listStaffProducts","/staff/products?limit=50")["items"]
        return next(p for p in row if p["sku_id"]==sku)

    def mov(self, sku, kind):
        rows=self.sql(f"""SELECT on_hand_before,reserved_before,on_hand_delta,reserved_delta,on_hand_after,reserved_after
                     FROM inventory_movement WHERE sku_id={int(sku)} AND fact_type='{kind}'
                     ORDER BY inventory_movement_id""")
        return [tuple(map(int,row.split())) for row in rows.splitlines()]

    def product_request(self, key, sku=None, quantity=1, *, actor=None, body=None, **kw):
        return self.write("submitProductRequest",OWN+"/product-requests",key,
                          body if body is not None else {"items":[line(sku,quantity)]},
                          actor=self.customer if actor is None else actor,want=201,**kw)

    def staff_order(self,oid,**kw):
        return self.get("getStaffOrder",ORDERS+str(oid),**kw)

    def customer_order(self,oid,*,actor=None,store=STORE,**kw):
        return self.get("getOwnOrder",f"/customer/stores/{store}/orders/{oid}",
                        actor=self.customer if actor is None else actor,**kw)

    def order_state(self,oid):
        return self.sql(f"SELECT order_status FROM consumption_order WHERE order_id={int(oid)}")

    def after_confirm(self,row):
        if "order_amount_version" not in row: return self.staff_order(order_id(row))
        return row

    def confirm(self,row,key,qty,*,staff="910001",actor=None,body=None,**kw):
        row=self.after_confirm(row)
        items=[{"order_item_id":row["items"][i]["order_item_id"],"confirmed_quantity":n}
               for i,n in enumerate(qty if isinstance(qty,(tuple,list)) else [qty])]
        payload={"order_amount_version":row["order_amount_version"],"order_performance_staff_id":staff,
                 "items":items,"final_receivable_amount":money(sum(x["confirmed_quantity"] for x in items)*10)}
        return self.write("confirmProductOrder",PRODUCT+"/"+order_id(row)+"/confirm",key,
                          payload if body is None else body,actor=actor,**kw)

    def counter(self,key,sku,qty=1,*,amount=None,actor=None,**kw):
        return self.write("createCounterProductOrder",PRODUCT,key,{"customer_id":None,
            "items":[line(sku,qty)],"final_receivable_amount":amount if amount is not None else money(qty*10)},
            actor=actor,want=201,**kw)

    def edit(self,row,key,qty=1,*,transport=False,fields=None,**kw):
        items=[{"order_item_id":row["items"][0]["order_item_id"],"confirmed_quantity":qty}]
        return self.write("editRequestedProductItems",PRODUCT+"/"+order_id(row)+"/items",key,{
            "order_amount_version":row["order_amount_version"],"items":items,
            **({"final_receivable_amount":money(qty*10)} if row["order"]["customer_visible_status"] != "pending" else {}),
            **(fields or {})},method="PATCH",transport_patch=transport,**kw)

    def cancel(self,row,key,**kw):
        return self.write("cancelUnsettledProductOrder",PRODUCT+"/"+order_id(row)+"/cancel",key,
                          {"order_amount_version":row["order_amount_version"],"audit_reason":None},**kw)

    def settlement(self,row,settlement=None):
        return f"{ORDERS}{order_id(row)}/settlements/{settlement or row['settlements'][0]['settlement_id']}"

    def receivable(self,row,key,amount,*,settlement=None,**kw):
        return self.write("adjustSettlementReceivable",self.settlement(row,settlement)+"/receivable",key,{
            "order_amount_version":row["order_amount_version"],"final_receivable_amount":amount,
            "manual_adjustment_reason":"   "},method="PATCH",transport_patch=True,**kw)

    def payment(self,row,key,*,settlement=None,amount=None,when=None,split=None,fields=None,**kw):
        s=next((s for s in row["settlements"] if s["settlement_id"]==settlement),row["settlements"][0])
        amount=amount or s["final_receivable_amount"]
        return self.write("recordInitialPayment",self.settlement(row,settlement)+"/payments",key,{
            "order_amount_version":row["order_amount_version"],"final_receivable_amount":amount,
            "payment_splits":split if split is not None else [{"payment_method":"cash","payment_amount":amount}],
            "payment_occurred_at":when or self.payment_time,
            **(fields or {})},want=201,**kw)

    def waive(self,row,key,*,settlement=None,why="  Fixture complimentary service  ",fields=None,**kw):
        return self.write("confirmWaiver",self.settlement(row,settlement)+"/waive",key,{
            "order_amount_version":row["order_amount_version"],"waiver_reason":why,**(fields or {})},**kw)

    def funds(self, oid, *, settlement=None):
        where=f"order_id={int(oid)}"+(f" AND settlement_id={int(settlement)}" if settlement else "")
        r=self.sql(f"""SELECT (SELECT COUNT(*) FROM payment_record WHERE {where}),
              (SELECT COUNT(*) FROM payment_split s JOIN payment_record r USING(payment_record_id)
                 WHERE r.order_id={int(oid)}{" AND r.settlement_id="+str(int(settlement)) if settlement else ""})""")
        return tuple(map(int,r.split()))

    def reservations(self, oid):
        return self.sql(f"SELECT reservation_status FROM inventory_reservation WHERE order_id={int(oid)} ORDER BY order_item_id").splitlines()

    def order_facts(self,oid):
        return self.sql(f"""
          SELECT CONCAT_WS('|',o.order_status,o.order_amount_version,COALESCE(o.order_hold_expires_at,'-')),
            (SELECT COALESCE(GROUP_CONCAT(CONCAT_WS(':',reservation_status,reserved_qty,COALESCE(expires_at,'-'),row_version)
                                        ORDER BY order_item_id),'') FROM inventory_reservation WHERE order_id=o.order_id),
            (SELECT COALESCE(GROUP_CONCAT(CONCAT_WS(':',settlement_status,COALESCE(final_receivable_amount,'-'))
                                        ORDER BY settlement_id),'') FROM order_settlement WHERE order_id=o.order_id),
            (SELECT COUNT(*) FROM payment_record WHERE order_id=o.order_id)
          FROM consumption_order o WHERE o.order_id={int(oid)}""")



def core(base, sql):
    t=Shop(base,sql)
    clerk,clerk_id=t.staff()
    stranger=t.login("customer","new")
    unassigned=t.login("staff","founder")
    outlet,foreign=t.other()
    a=t.create_sku("freeze-dried",5,recommended=True)
    b=t.create_sku("second-public")
    hidden=t.create_sku("hidden",enabled=False)
    other=t.create_sku("foreign",actor=foreign,store=outlet)
    sku=a["sku_id"]
    public=lambda op,path,**kw:t.get(op,path,actor=t.public,**kw)
    visible=public("listPublicProducts",PUBLIC+"?limit=1")
    assert visible["next_cursor"] and len(visible["items"])==1
    next_=public("listPublicProducts",PUBLIC+"?"+urlencode({"limit":1,"cursor":visible["next_cursor"]}))
    assert {visible["items"][0]["sku_id"],next_["items"][0]["sku_id"]}=={sku,b["sku_id"]}
    assert next_["next_cursor"] is None
    picks=public("listPublicProducts",PUBLIC+"?"+urlencode({"recommended":"true","q":"freeze","product_category_id":t.category}))
    row,=picks["items"]
    assert row["sku_id"]==sku and row["inventory_status"]=="available"
    assert set(row)==set(SPEC["components"]["schemas"]["ProductPublic"]["properties"])
    assert not {"on_hand_inventory_qty","available_inventory_qty","reserved_inventory_qty","purchase_unit_price"}&set(row)
    for p in (a,b):
        read=public("getPublicProduct",PUBLIC+"/"+p["product_id"])
        assert read["sku_id"]==p["sku_id"]
    assert public("getPublicProduct",PUBLIC+"/"+b["product_id"])["inventory_status"]=="out_of_stock"
    missing=public("getPublicProduct",PUBLIC+"/"+ABSENT,failure=MISSING)
    for product_id in (hidden["product_id"],other["product_id"],sku):
        assert problem(public("getPublicProduct",PUBLIC+"/"+product_id,failure=MISSING))==problem(missing)

    def cart(who=t.customer,path=OWN,**kw):
        return t.get("getCart",path+"/cart",actor=who,**kw)
    assert cart()=={"cart_id":None,"row_version":None,"items":[],"cart_note":None}
    body={"items":[{"sku_id":sku,"cart_quantity":2}],"cart_note":"Fixture: keep aside"}
    def replace(key,data,actor=t.customer,**kw):
        return t.write("replaceCart",OWN+"/cart",key,data,actor=actor,method="PUT",**kw)
    # A second shared read must not block the cart write; an exclusive SKU read would wait.
    with ThreadPoolExecutor(max_workers=1) as pool:
        holder=pool.submit(sql, f"START TRANSACTION; SELECT sku_id FROM product_sku WHERE "
                           f"store_id={STORE} AND sku_id={int(sku)} FOR SHARE; "
                           "SELECT GET_LOCK('m31b-cart-sku-share',0); DO SLEEP(6); COMMIT;")
        eventually(lambda:sql("SELECT IS_USED_LOCK('m31b-cart-sku-share')"),
                   lambda x:x!="NULL","fixture did not take the shared SKU lock",4)
        once=replace("put-cart",body)
        assert not holder.done(), "cart write waited for the shared SKU lock to end"
        holder.result(timeout=10)
    assert once==replace("put-cart",body)==cart()
    print("PASS cart save while another transaction holds a shared SKU lock, with zero inventory change",flush=True)
    assert once["items"][0]["cart_quantity"]==2 and once["cart_note"]==body["cart_note"]
    assert cart(stranger)["cart_id"] is None and cart(path=f"/customer/stores/{outlet}")["cart_id"] is None
    t.stock(sku,(5,0,5))
    replace("wrong-cart-version",{**body,"row_version":"998"},failure=VERSION)
    replace("null-note",{**body,"cart_note":None},failure=INVALID)
    for tag,p in (("foreign",other),("missing",{"sku_id":ABSENT})):
        replace(tag+"-cart",{"items":[{"sku_id":p["sku_id"],"cart_quantity":2}]},failure=MISSING)
        t.product_request(tag+"-order",p["sku_id"],failure=MISSING)
    assert cart()==once
    request_body={"cart_id":once["cart_id"],"row_version":once["row_version"]}
    forged=t.product_request("other-cart",body=request_body,actor=stranger,failure=MISSING)
    absent=t.product_request("absent-cart",body={**request_body,"cart_id":ABSENT},actor=stranger,failure=MISSING)
    assert problem(forged)==problem(absent)
    t.product_request("stale-cart-submit",body={**request_body,"row_version":"998"},failure=VERSION)
    request=t.product_request("cart-submit",body=request_body)
    assert t.product_request("cart-submit",body=request_body)==request
    assert cart()["cart_id"]==once["cart_id"] and cart()["items"]==[] and int(cart()["row_version"])>int(once["row_version"])
    projection(request,"pending");t.stock(sku,(5,0,5))
    oid=order_id(request)
    assert len(request["items"])==1 and request["items"][0]["requested_quantity"]==2
    assert t.order_state(oid)=="requested" and t.reservations(oid)==[] and t.funds(oid)==(0,0)
    requested=t.staff_order(oid)
    assert requested["order_performance_staff_id"] is None
    common={"order_amount_version":requested["order_amount_version"],
            "items":[{"order_item_id":requested["items"][0]["order_item_id"],"confirmed_quantity":2}],
            "final_receivable_amount":"20.00"}
    t.confirm(requested,"missing-attribution",2,body=common,failure=INVALID)
    outsider_id=t.get("getSessionContext","/auth/session",actor=foreign)["staff_context"]["staff_id"]
    t.confirm(requested,"foreign-attribution",2,body={**common,"order_performance_staff_id":outsider_id},failure=MISSING)
    t.confirm(requested,"not-an-employee",2,actor=unassigned,failure=(403,"ACTION_FORBIDDEN"))
    t.confirm(requested,"customer-not-staff",2,actor={**t.customer,"audience":"staff"},failure=(403,"APP_AUDIENCE_MISMATCH"))
    t.confirm(requested,"no-session",2,actor={"audience":"staff"},failure=(401,"AUTH_REQUIRED"))
    assert t.order_facts(oid).startswith("requested|") and t.reservations(oid)==[]
    valid={**common,"order_performance_staff_id":clerk_id,"audit_reason":None}
    confirmed=t.confirm(requested,"confirm-main",2,actor=clerk,body=valid)
    assert confirmed==t.confirm(requested,"confirm-main",2,actor=clerk,body={k:v for k,v in valid.items() if k!="audit_reason"})
    assert confirmed["order_performance_staff_id"]==clerk_id
    assert confirmed["items"][0]["order_item_id"]==request["items"][0]["order_item_id"]
    assert confirmed["items"][0]["requested_quantity"]==confirmed["items"][0]["confirmed_quantity"]==2
    projection(confirmed,"pending_settlement");projection(t.customer_order(oid),"pending_settlement")
    t.stock(sku,(5,2,3));assert t.reservations(oid)==["held"] and t.mov(sku,"sale")==[]
    assert t.mov(sku,"reserve")==[(5,0,0,2,5,2)]
    snapshot=t.order_facts(oid)
    t.payment(confirmed,"wallet-deferred",actor=clerk,split=[{"payment_method":"wallet","payment_amount":"20.00"}],
              failure=(503,"DEPENDENCY_UNAVAILABLE"))
    t.payment(confirmed,"external-deferred",actor=clerk,split=[{"payment_method":"wechat","payment_amount":"20.00","external_collection_id":"1"}],
              failure=(503,"DEPENDENCY_UNAVAILABLE"))
    t.payment(confirmed,"coupon-deferred",actor=clerk,fields={"coupon_lock_token":"fixture"},failure=(422,"COUPON_UNAVAILABLE"))
    assert t.order_facts(oid)==snapshot and t.mov(sku,"sale")==[] and t.stock(sku)==(5,2,3)
    paid=t.payment(confirmed,"pay-main",actor=clerk)
    assert paid==t.payment(confirmed,"pay-main",actor=clerk)
    assert paid["settlement"]["paid_amount"]=="20.00" and paid["settlement"]["settlement_status"]=="paid"
    t.stock(sku,(3,0,3));assert t.reservations(oid)==["sold"] and t.funds(oid)==(1,1)
    assert t.mov(sku,"sale")==[(5,2,-2,-2,3,0)]
    own=t.customer_order(oid); projection(own,"completed"); assert own["order"]["paid_amount"]=="20.00"
    assert oid in {r["order_id"] for r in t.get("listOwnOrders",OWN+"/orders?order_type=product",actor=t.customer)["items"]}
    print("PASS public product-vs-SKU identity and whitelist, cart no reservation, clerk confirmation 5/2/3, paid sale once 3/0/3 and customer bill",flush=True)

    before=t.order_facts(oid)
    expected=problem(t.customer_order(ABSENT,failure=MISSING))
    assert problem(t.customer_order(oid,actor=stranger,failure=MISSING))==expected
    assert problem(t.customer_order(oid,store=outlet,failure=MISSING))==expected
    expected=problem(t.staff_order(ABSENT,actor=foreign,failure=MISSING))
    assert problem(t.staff_order(oid,actor=foreign,failure=MISSING))==expected
    ref={"order_amount_version":confirmed["order_amount_version"],"order_item_id":confirmed["items"][0]["order_item_id"],
         "returned_qty":1,"resale_qty":0,"received_at":happened(30)}
    for action,op,data in (("confirm","confirmProductOrder",valid),("cancel","cancelUnsettledProductOrder",{"order_amount_version":"1"}),
                           ("returns","recordActualProductReturn",ref)):
        def attempt(x):
            return problem(t.write(op,PRODUCT+"/"+x+"/"+action,"foreign-"+action+"-"+x,data,actor=foreign,failure=MISSING))
        assert attempt(oid)==attempt(ABSENT)
    t.api("logoutSession","DELETE","/auth/session",**clerk,want=204)
    t.payment(confirmed,"pay-main",actor=clerk,failure=(401,"SESSION_REVOKED"))
    assert t.order_facts(oid)==before and t.funds(oid)==(1,1)
    clerk=t.login("staff","join")

    fix=t.create_sku("stock-correction",5)["sku_id"]
    hold=t.counter("stock-lock",fix,2,actor=clerk)
    assert hold["customer_id"] is None and hold["order_performance_staff_id"]==clerk_id
    assert sql(f"SELECT customer_id FROM consumption_order WHERE order_id={int(order_id(hold))}")=="NULL"
    t.stock(fix,(5,2,3))
    original=sql(f"""SELECT CAST(item_input AS CHAR),stock_intake_quantity,purchase_unit_price
                  FROM stock_intake_item WHERE sku_id={int(fix)}""")
    version=t.view_sku(fix)["row_version"]
    adj_path="/staff/products/"+fix+"/inventory-adjustments"
    def adjust(key,qty,ver,reason=None,**kw):
        return t.write("adjustInventory",adj_path,key,{"row_version":ver,"on_hand_inventory_qty":qty,"audit_reason":reason},
                       actor=clerk,**kw)
    corrected=adjust("real-correction",4,version,"  Counted on shelf  ")
    t.stock(fix,(4,2,2))
    assert t.mov(fix,"adjust")==[(5,2,-1,0,4,2)]
    assert adjust("real-correction",4,version,"  Counted on shelf  ")==corrected
    adjust("reserved-floor",1,corrected["row_version"],failure=STOCKOUT)
    adjust("old-version",4,version,failure=VERSION)
    noop=adjust("adjust-noop",4,corrected["row_version"])
    assert noop==corrected and t.mov(fix,"adjust")==[(5,2,-1,0,4,2)]
    assert sql(f"SELECT audit_reason FROM audit_log WHERE store_id={STORE} AND action_key LIKE '%adjust%' AND object_id='{int(fix)}'")=="Counted on shelf"
    assert sql(f"SELECT CAST(item_input AS CHAR),stock_intake_quantity,purchase_unit_price FROM stock_intake_item WHERE sku_id={int(fix)}")==original
    for candidate in (other["sku_id"],ABSENT):
        p=t.write("adjustInventory",f"/staff/products/{candidate}/inventory-adjustments","adjust-missing-"+candidate,
                  {"row_version":"1","on_hand_inventory_qty":2},actor=clerk,failure=MISSING)
        if candidate!=ABSENT: outside=p
        else: assert problem(p)==problem(outside)
    t.cancel(hold,"cancel-adjusted",actor=clerk)
    t.stock(fix,(4,0,4));assert t.reservations(order_id(hold))==["released"]
    print("PASS anonymous counter order, authorized stock correction delta, reserve floor, stale and NOOP replay, immutable intake",flush=True)

    edited_sku=t.create_sku("edit-lines",6)["sku_id"]
    active=t.confirm(t.product_request("edit-request",edited_sku,3),"edit-confirm",3)
    expiry=active["order_hold_expires_at"]
    t.stock(edited_sku,(6,3,3))
    t.edit(active,"empty-items",fields={"items":[]},failure=INVALID)
    t.edit(active,"no-item-swap",fields={"items":[{"order_item_id":requested["items"][0]["order_item_id"],"confirmed_quantity":1}]},failure=MISSING)
    bogus=Request(base+PRODUCT+"/"+order_id(active)+"/items",method="POST",
        headers={"Content-Type":"application/json","X-Miniapp-Client":"staff","Authorization":"Bearer "+t.owner["token"],"Idempotency-Key":"m31b-wrong-method"},
        data=json.dumps({"order_amount_version":active["order_amount_version"],"items":[],
                         "final_receivable_amount":"0.00"}).encode())
    try:
        with urlopen(bogus,timeout=8) as response:
            raise AssertionError(("plain POST matched PATCH",response.status))
    except HTTPError as e:
        assert e.code in {404,405},e.code
        e.close()
    one=t.edit(active,"reduce",1,fields={"audit_reason":"   "})
    assert t.edit(active,"reduce",1,transport=True,fields={"audit_reason":None})==one
    assert one["items"][0]["requested_quantity"]==3 and one["items"][0]["confirmed_quantity"]==1
    assert one["order_hold_expires_at"]==expiry
    t.stock(edited_sku,(6,1,5));assert t.mov(edited_sku,"release")==[(6,3,0,-2,6,1)]
    assert t.mov(edited_sku,"sale")==[]
    cancelled=t.edit(one,"remove-all",0,transport=True)
    projection(cancelled,"cancelled")
    assert t.order_state(order_id(cancelled))=="cancelled" and cancelled["items"][0]["confirmed_quantity"]==0
    assert cancelled["items"][0]["requested_quantity"]==3
    t.stock(edited_sku,(6,0,6));assert t.mov(edited_sku,"release")==[(6,3,0,-2,6,1),(6,1,0,-1,6,0)]
    assert t.reservations(order_id(cancelled))==["released"] and t.funds(order_id(cancelled))==(0,0)
    print("PASS valid PATCH plus POST-override, stable expiry, 3→1 release, zero-all cancels with history, bare POST rejected",flush=True)

    sold=t.counter("returns-order",edited_sku,3)
    receipt=t.payment(sold,"returns-pay")
    done=t.staff_order(order_id(sold))
    version=done["order_amount_version"]
    def return_(tag,qty,resale,**kw):
        return t.write("recordActualProductReturn",PRODUCT+"/"+order_id(sold)+"/returns",tag,
            {"order_amount_version":version,"order_item_id":done["items"][0]["order_item_id"],
             "returned_qty":qty,"resale_qty":resale,"received_at":received},want=201,**kw)
    received=happened(30)
    r1=return_("returned-two",2,1)
    assert return_("returned-two",2,1)==r1
    t.stock(edited_sku,(4,0,4));assert t.mov(edited_sku,"return")==[(3,0,1,0,4,0)]
    return_("too-many-returned",2,1,failure=(422,"BUSINESS_RULE_VIOLATION"))
    return_("resale-too-many",1,2,failure=INVALID)
    bad_time={"order_amount_version":version,"order_item_id":done["items"][0]["order_item_id"],
              "returned_qty":1,"resale_qty":0,"received_at":"0001-01-01T00:00:00Z"}
    t.write("recordActualProductReturn",PRODUCT+"/"+order_id(sold)+"/returns","early-datetime",bad_time,failure=INVALID)
    damaged=return_("last-damaged",1,0)
    for item in (r1,damaged):
        assert sql(f"SELECT COUNT(*) FROM audit_log WHERE action_key='product.return' AND object_type='product_return' "
                   f"AND object_id='{int(item['product_return_id'])}'")=="1"
    t.stock(edited_sku,(4,0,4));assert t.mov(edited_sku,"return")==[(3,0,1,0,4,0)]
    assert sql(f"SELECT returned_qty,resale_qty FROM product_return WHERE order_id={int(order_id(sold))} ORDER BY product_return_id")=="2\t1\n1\t0"
    assert t.funds(order_id(sold))==(1,1) and t.staff_order(order_id(sold))["order_amount_version"]==version
    assert t.payment(sold,"returns-pay")==receipt
    assert sql("SELECT COUNT(*) FROM refund_record")=="0" and sql("SELECT COUNT(*) FROM wallet_ledger")=="0"
    print("PASS actual return of original sold line: resale +1, final damaged return +0, idempotent and no refund ledger",flush=True)

    # Tie creation timestamps deliberately to check the unchanged global order list keyset.
    ids=[oid,order_id(hold),order_id(active),order_id(sold)]
    sql("UPDATE consumption_order SET created_at=TIMESTAMP('2025-01-02','03:04:05.123') WHERE order_id IN ("+
        ",".join(str(int(i)) for i in ids)+")")
    seen=[];cursor=None
    while True:
        page=t.get("listStaffOrders","/staff/orders?"+urlencode({"order_type":"product","limit":1,
                    **({"cursor":cursor} if cursor else {})}))
        seen.extend(order_id(o) for o in page["items"])
        nextcursor=page["next_cursor"]
        if nextcursor is None: break
        assert nextcursor != cursor and len(seen)<30
        cursor=nextcursor
    assert seen==sorted(ids,key=int,reverse=True), (seen,ids)
    print("PASS unchanged /staff/orders descending timestamp/ID keyset with identical millisecond ties and one-item pages",flush=True)
    pending=t.after_confirm(t.product_request("pending-edit-request",sku,3))
    before_units=t.stock(sku);before_facts=t.mov(sku,"release")
    # No confirmed reservation may be manufactured just because a staff member edits a proposed quantity.
    pending_id=int(order_id(pending))
    t.edit(pending,"pending-early-price",1,fields={"final_receivable_amount":"0.00"},failure=CONFLICT)
    assert t.staff_order(str(pending_id))==pending
    assert sql(f"SELECT COUNT(*) FROM order_settlement WHERE store_id={STORE} AND order_id={pending_id}")=="0"
    edited=t.edit(pending,"pending-first-edit",1,transport=True)
    assert edited["order"]["final_receivable_amount"] is None and not edited["settlements"]
    assert sql(f"SELECT COUNT(*) FROM order_settlement WHERE store_id={STORE} AND order_id={pending_id}")=="0"
    projection(edited,"pending")
    assert edited["items"][0]["requested_quantity"]==3 and t.reservations(order_id(edited))==[]
    last=t.cancel(edited,"pending-after-edit-cancel")
    projection(last,"cancelled")
    assert t.stock(sku)==before_units and t.mov(sku,"release")==before_facts
    assert t.funds(order_id(last))==(0,0)
    print("PASS pre-confirmation edit and cancel preserve request history with zero reservation/release",flush=True)

def waiver(base, sql):
    t=Shop(base,sql)
    clerk,clerk_id=t.staff()
    sku=t.create_sku("giveaway",9)["sku_id"]
    zeroed=t.counter("giveaway-open",sku,2,actor=clerk)
    zid=order_id(zeroed)
    t.receivable(zeroed,"giveaway-adjust","0.00",actor=clerk)
    zero=t.staff_order(zid)
    t.stock(sku,(9,2,7))
    assert t.mov(sku,"sale")==[] and t.funds(zid)==(0,0) and t.reservations(zid)==["held"]
    t.waive(zero,"missing-reason",why="   ",actor=clerk,failure=INVALID)
    t.waive(zero,"explicit-null-reason",why=None,actor=clerk,failure=INVALID)
    t.waive(zero,"token-unavailable",actor=clerk,fields={"coupon_lock_token":"not-supported"},failure=(422,"COUPON_UNAVAILABLE"))
    t.waive(zeroed,"stale-waiver",actor=clerk,failure=VERSION)
    assert t.order_state(zid)=="open"
    answers=race(lambda:t.waive(zero,"giveaway-waive",actor=clerk),
                 lambda:choice(lambda:t.payment(zero,"not-a-payment",actor=clerk,amount="20.00"),
                               {(409,"RECEIVABLE_AMOUNT_CONFLICT"),VERSION,CONFLICT}))
    free=answers[0]
    assert answers[1][0] is False and free["paid_amount"]=="0.00" and free["settlement_status"]=="waived"
    assert t.waive(zero,"giveaway-waive",actor=clerk)==free
    assert free["settled_at"] and t.funds(zid)==(0,0)
    assert t.reservations(zid)==["sold"] and t.mov(sku,"sale")==[(9,2,-2,-2,7,0)]
    projection(t.staff_order(zid),"completed")
    s_id=free["settlement_id"]
    assert sql(f"SELECT waiver_reason FROM order_settlement WHERE settlement_id={int(s_id)}")=="Fixture complimentary service"
    assert sql(f"SELECT COUNT(*) FROM audit_log WHERE store_id={STORE} AND object_type='order_settlement' AND object_id='{int(s_id)}' AND action_key LIKE '%waive%'")=="1"
    assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE store_id={STORE} AND subject_id='{int(zid)}' AND event_type LIKE '%waive%'")=="1"
    paid=t.counter("positive-race",sku,1,actor=clerk)
    a,b=race(lambda:t.payment(paid,"positive-race-pay",actor=clerk),
             lambda:choice(lambda:t.waive(paid,"positive-race-waive",actor=clerk),
                           {(409,"RECEIVABLE_AMOUNT_CONFLICT"),(422,"BUSINESS_RULE_VIOLATION"),VERSION,CONFLICT}))
    assert a["settlement"]["settlement_status"]=="paid" and not b[0]
    t.stock(sku,(6,0,6))
    assert t.funds(order_id(paid))==(1,1)
    assert t.mov(sku,"sale")==[(9,2,-2,-2,7,0),(7,1,-1,-1,6,0)]

    def coupon_lock(oid,bid):
        sql(f"""
INSERT INTO coupon_template(store_id,coupon_name,terms_json) VALUES({STORE},'Fixture only',JSON_OBJECT());
INSERT INTO coupon_instance(store_id,customer_id,coupon_template_id,coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until)
VALUES({STORE},910001,LAST_INSERT_ID(),'manual_grant','coupon',JSON_OBJECT(),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 1 DAY);
INSERT INTO coupon_settlement_lock(store_id,coupon_instance_id,customer_id,entitlement_kind,order_id,
  settlement_id,lock_token,locked_at,lock_expires_at)
VALUES({STORE},LAST_INSERT_ID(),910001,'coupon',{int(oid)},{int(bid)},RANDOM_BYTES(16),
  UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 10 MINUTE)
""")

    care=t.write("createServiceItem","/owner/service-items","waiver-care-definition",{
        "business_item_category":"other","service_item_name":"Local finish care","reference_price":"8.00"},want=201)["service_item_id"]
    wash_check={"check_kind":"wash_groom",**{x:{"result":"no_obvious_issue"} for x in
        ("skin","ears","eyes","mouth","nails","coat")}}
    care_check={"check_kind":"independent_care","general":{"result":"no_obvious_issue"}}
    for kind,item,check in (("wash_groom","910001",wash_check),("independent_care",care,care_check)):
        order=t.write("createQuickServiceOrder","/staff/service-orders","service-"+kind,{"customer_id":"910001",
            "entry_kind":"temporary","items":[{"pet_id":"910001","service_item_id":item,
                "item_original_unit_price":"0.00" if kind!="wash_groom" else "10.00","pre_service_check_items":check}]},want=201)
        oid=order_id(order);sid,=order["service_record_ids"]
        assert order["order"]["order_type"]==kind
        if kind=="wash_groom":
            t.receivable(order,"waiver-wash-zero","0.00")
            order=t.staff_order(oid)
        assert order["settlements"][0]["final_receivable_amount"]=="0.00"
        raw=t.order_facts(oid)
        t.waive(order,"incomplete-"+kind,actor=clerk,failure=CONFLICT)
        assert t.order_facts(oid)==raw and t.funds(oid)==(0,0) and t.order_state(oid)=="open"
        p=f"/staff/service-records/{sid}"
        svc=t.get("getStaffService",p)
        t.write("completeService",p+"/complete","complete-"+kind,{"service_record_version":svc["service_record_version"],
           "post_service_has_new_abnormality":False,"service_summary":"Fixture work finished"})
        order=t.staff_order(oid)
        bid=order["settlements"][0]["settlement_id"]
        if kind=="wash_groom":
            on_hold=t.write("holdSettlement",t.settlement(order)+"/hold","hold-before-waive",
                {"order_amount_version":order["order_amount_version"],"audit_reason":None},actor=clerk)
            assert on_hold["order_on_hold"] and on_hold["order_held_at"]
            order=t.staff_order(oid)
            coupon_lock(oid,bid)
            t.waive(order,"active-coupon-lock",actor=clerk,failure=(422,"COUPON_UNAVAILABLE"))
            assert sql(f"SELECT COUNT(*) FROM coupon_settlement_lock WHERE settlement_id={int(bid)}")=="1"
            # Setup created the lock directly only because coupons are out of scope.
            sql(f"DELETE FROM coupon_settlement_lock WHERE settlement_id={int(bid)}")
        x,y=race(lambda:choice(lambda:t.waive(order,"waive-1-"+kind,actor=clerk),{VERSION,CONFLICT}),
                 lambda:choice(lambda:t.waive(order,"waive-2-"+kind,actor=clerk),{VERSION,CONFLICT}))
        assert sum(map(lambda q:q[0],(x,y)))==1,(kind,x,y)
        granted=next(r[1] for r in (x,y) if r[0])
        key="waive-"+("1-" if x[0] else "2-")+kind
        assert t.waive(order,key,actor=clerk)==granted
        assert granted["settlement_status"]=="waived" and granted["final_receivable_amount"]==granted["paid_amount"]=="0.00"
        assert t.funds(oid)==(0,0) and t.order_state(oid)=="completed"
        assert int(granted["order_amount_version"])>int(order["order_amount_version"])
        if kind=="wash_groom":
            assert granted["order_held_at"]==on_hold["order_held_at"] and granted["order_hold_released_at"]
            assert not granted["order_on_hold"]
        projection(t.customer_order(oid),"completed")
    print("PASS paid/waive and duplicate-waive races, zero-receivable product exits once, real wash/care eligibility, active coupon block, hold release",flush=True)

    pet=t.write("createLocalPet","/staff/customers/910001/pets","waiver-boarding-pet",{
        "pet_name":"Fixture second pet","pet_type":"cat","pet_breed":"Domestic"},want=201)["pet_id"]
    start=(datetime.now(timezone(timedelta(hours=8)))-timedelta(days=3)).replace(hour=15,minute=0,second=0,microsecond=0)
    expected=start+timedelta(days=4)
    checkout_a=start+timedelta(days=1)
    checkout_b=start+timedelta(days=2)
    group=t.write("createBoardingOrder","/staff/boarding-orders","waiver-boarding-admit",{
        "customer_id":"910001","items":[{"pet_id":p,"item_original_unit_price":"10.00","check_in_at":start.isoformat(),
            "expected_checkout_at":expected.isoformat(),"boarding_admission_check_status":"no_obvious_issue",
            "boarding_admission_decision":"accepted"} for p in ("910001",pet)]},want=201)
    oid=order_id(group)
    a,b=group["boarding_ids"]
    assert not group["settlements"]
    # A normal checkout never produces a pre-checkout batch. A deliberately inconsistent pending
    # fixture exercises the contract's fail-closed business qualification, rather than 404.
    impossible=sql(f"""
INSERT INTO order_settlement(store_id,order_id,settlement_scope,settlement_status,
  original_receivable_amount,final_receivable_amount,created_at)
VALUES({STORE},{int(oid)},'boarding_batch','pending',0,0,UTC_TIMESTAMP(3));
SET @fixture_batch=LAST_INSERT_ID();
INSERT INTO boarding_settlement_item(store_id,order_id,settlement_id,boarding_id,order_item_id,rate_snapshot,nights_snapshot)
SELECT store_id,order_id,@fixture_batch,boarding_id,order_item_id,10.00,0 FROM boarding_stay WHERE boarding_id={int(a)};
SELECT @fixture_batch;
""").splitlines()[-1]
    group=t.staff_order(oid)
    t.waive(group,"boarding-still-in-house",settlement=impossible,actor=clerk,failure=CONFLICT)
    assert t.funds(oid)==(0,0) and t.order_state(oid)=="open"
    assert sql(f"SELECT settlement_status FROM order_settlement WHERE settlement_id={int(impossible)}")=="pending"
    sql(f"DELETE FROM boarding_settlement_item WHERE settlement_id={int(impossible)};"
        f"DELETE FROM order_settlement WHERE settlement_id={int(impossible)}")
    def checkout(bid,at,label):
        who=t.get("getStaffBoarding","/staff/boardings/"+bid)
        root=t.staff_order(oid)
        batch=t.write("confirmBoardingCheckout",ORDERS+oid+"/boarding-checkouts",label,{
            "order_amount_version":root["order_amount_version"],"items":[{"boarding_id":bid,
            "row_version":who["row_version"],"check_in_at":who["check_in_at"],"actual_checkout_at":at.isoformat()}]},want=201)
        return batch["settlement_id"]
    first=checkout(a,checkout_a,"A-checkout")
    t.receivable(t.staff_order(oid),"A-zero","0.00",settlement=first)
    ag=t.staff_order(oid)
    waived=t.waive(ag,"A-waive",settlement=first,actor=clerk)
    assert waived["settlement_scope"]=="boarding_batch" and waived["boarding_ids"]==[a]
    assert t.waive(ag,"A-waive",settlement=first,actor=clerk)==waived
    assert t.order_state(oid)=="open" and t.funds(oid,settlement=first)==(0,0)
    assert t.get("getStaffBoarding","/staff/boardings/"+b)["boarding_status"]=="in_store"
    second=checkout(b,checkout_b,"B-checkout")
    assert t.order_state(oid)=="open"
    assert t.payment(t.staff_order(oid),"B-paid",settlement=second,actor=clerk)["settlement"]["settlement_status"]=="paid"
    assert t.order_state(oid)=="completed"
    projection(t.customer_order(oid),"completed")
    assert {s["settlement_status"] for s in t.staff_order(oid)["settlements"]}=={"paid","waived"}
    assert t.funds(oid)==(1,1) and sql("SELECT COUNT(*) FROM wallet_ledger")=="0"
    print("PASS boarding waiver forbidden before departure; batch A waived with B still boarded; close only after batch B leaves and pays",flush=True)

def expiry(base, sql, restart):
    t=Shop(base,sql)
    clerk,_=t.staff()
    sku=t.create_sku("last-one",1)["sku_id"]
    attr=lambda now:now.astimezone(NOW)
    def wall_now():
        return utc(sql("SELECT DATE_FORMAT(UTC_TIMESTAMP(3),'%Y-%m-%dT%H:%i:%s.%f+00:00')"))
    def deadline(row):
        value=row["order_hold_expires_at"]
        same=sql(f"""SELECT COUNT(*) FROM inventory_reservation r
          JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
          WHERE r.order_id={int(order_id(row))} AND r.reservation_status='held'
              AND r.expires_at <=> o.order_hold_expires_at""")
        assert same==str(len(row["items"])) and t.staff_order(order_id(row))["order_hold_expires_at"]==value
        return attr(utc(value)) if value else None
    def retime(row, target):
        if isinstance(target, datetime):
            point="'"+target.astimezone(NOW).strftime("%Y-%m-%d %H:%M:%S.%f")+"'"
        else:
            point=f"TIMESTAMPADD(MICROSECOND,{int(target)*1000},UTC_TIMESTAMP(3))"
        oid=int(order_id(row))
        sql(f"""SET @exp={point};
        START TRANSACTION;
        UPDATE consumption_order SET order_hold_expires_at=@exp WHERE order_id={oid};
        UPDATE inventory_reservation SET expires_at=@exp WHERE order_id={oid} AND reservation_status='held';
        COMMIT""")
    operands=[t.after_confirm(t.product_request("last-one-"+str(i),sku)) for i in range(2)]
    low=wall_now()
    won=race(*(lambda i=i:choice(lambda:t.confirm(operands[i],f"race-last-{i}",1,actor=clerk),{STOCKOUT}) for i in range(2)))
    hi=wall_now()
    assert sum(x[0] for x in won)==1,won
    first=next(x[1] for x in won if x[0])
    loser=operands[next(idx for idx,x in enumerate(won) if not x[0])]
    assert t.order_state(order_id(loser))=="requested" and t.reservations(order_id(loser))==[] and t.funds(order_id(loser))==(0,0)
    expiry_time=deadline(first)
    assert low+timedelta(hours=24)<=expiry_time<=hi+timedelta(hours=24),(low,expiry_time,hi)
    t.stock(sku,(1,1,0))
    paid=t.payment(first,"last-pay",actor=clerk)
    assert t.payment(first,"last-pay",actor=clerk)==paid and t.reservations(order_id(first))==["sold"]
    t.stock(sku,(0,0,0));assert t.mov(sku,"sale")==[(1,1,-1,-1,0,0)]
    print("PASS exactly one reservation for last unit, default 24 hours and paid-before-expiry once",flush=True)

    legacy=t.create_sku("fixed-clock",24)["sku_id"]
    def rule(expr):sql(f"UPDATE store SET product_hold_rule={expr} WHERE store_id={STORE}")
    for n in (2,6,12,48):
        rule(f"JSON_OBJECT('kind','hours','value',{n})")
        low=wall_now()
        e=t.counter(f"rule-{n}",legacy)
        end=deadline(e);hi=wall_now()
        assert low+timedelta(hours=n)<=end<=hi+timedelta(hours=n),(n,low,end,hi)
        t.cancel(e,f"rule-cancel-{n}",actor=clerk)
    rule("JSON_OBJECT('kind','never')")
    no_auto=t.counter("rule-never",legacy)
    assert deadline(no_auto) is None
    rule("JSON_OBJECT('kind','hours','value',2)")
    assert deadline(no_auto) is None
    high=t.counter("rule-two",legacy,2)
    prior=deadline(high)
    rule("JSON_OBJECT('kind','hours','value',48)")
    assert t.counter("rule-two",legacy,2)==high
    sh=t.edit(high,"edit-no-extend",transport=True)
    assert deadline(sh)==prior
    t.cancel(sh,"two-hours-cancel")

    # The production Data.now() issues SELECT UTC_TIMESTAMP(3). Set only this fixture's
    # Connector/J session timestamp to a millisecond-exact instant, retaining the same DB.
    # A real draft stamped by the application proves it is using that exact clock.
    frozen=wall_now().replace(microsecond=0)+timedelta(milliseconds=321)
    moment=f"{frozen.timestamp():.3f}"
    before=t.counter("one-ms-before",legacy)
    equal=[t.counter(f"exact-{k}",legacy,amount=amount) for k,amount in (("pay","10.00"),("waive","0.00"),("edit","10.00"))]
    after=[t.counter(f"late-{k}",legacy,amount=amount) for k,amount in (("pay","10.00"),("waive","0.00"),("edit","10.00"))]
    retime(before,frozen+timedelta(milliseconds=1))
    for row in equal: retime(row,frozen)
    for row in after: retime(row,frozen-timedelta(milliseconds=1))
    restart(clock=moment)
    t.owner=t.login("staff","owner");clerk=t.login("staff","join");t.customer=t.login("customer","customer")
    mark=t.write("startStockIntake","/staff/stock-intakes","stamp-sql-clock",{"stock_intake_method":"manual"},want=201)
    time_seen=utc(sql(f"""SELECT DATE_FORMAT(created_at,'%Y-%m-%dT%H:%i:%s.%f+00:00')
                           FROM stock_intake WHERE stock_intake_id={int(mark['stock_intake_id'])}"""))
    assert time_seen==frozen,(time_seen,frozen)
    one_ms=t.payment(before,"pay-just-before",actor=clerk)
    assert one_ms["settlement"]["settlement_status"]=="paid"
    for label,group in (("equal",equal),("after",after)):
        snapshots=[t.order_facts(order_id(row)) for row in group]
        assert all(q.startswith("open|") and "held" in q for q in snapshots)
        outcomes=(lambda:t.payment(group[0],label+"-pay",actor=clerk,failure=CONFLICT),
                  lambda:t.waive(group[1],label+"-waive",actor=clerk,failure=CONFLICT),
                  lambda:t.edit(group[2],label+"-edit",transport=label=="equal",actor=clerk,failure=CONFLICT))
        for fn in outcomes: fn()
        assert snapshots==[t.order_facts(order_id(row)) for row in group],label
        assert all(t.funds(order_id(r))==(0,0) and t.reservations(order_id(r))==["held"] for r in group)
    assert t.mov(legacy,"sale")==[(24,8,-1,-1,23,7)]
    print("PASS verified MySQL clock at deadline-1ms, exact and late; paused scanner cannot hide rejection of pay, waive and edit",flush=True)

    # Simultaneous manual cancellation and payment share the same order lock, with one terminal
    # transition. The numeric-clock restart above is now removed; run the actual scheduler.
    restart(overrides=SCANNER_TEST)
    t.owner=t.login("staff","owner");clerk=t.login("staff","join");t.customer=t.login("customer","customer")
    for group in (equal,after):
        for row in group:
            oid=order_id(row)
            eventually(lambda:t.order_state(oid),lambda s:s=="expired","scheduler ignores held overdue root")
            assert t.reservations(oid)==["released"] and t.funds(oid)==(0,0)
            projection(t.customer_order(oid,actor=t.customer) if row["customer_id"] else t.staff_order(oid),"cancelled")
    assert t.reservations(order_id(no_auto))==["held"] and t.order_state(order_id(no_auto))=="open"
    assert t.payment(before,"pay-just-before",actor=clerk)==one_ms
    assert t.reservations(order_id(before))==["sold"] and t.order_state(order_id(before))=="completed"
    assert t.payment(first,"last-pay",actor=clerk)==paid
    assert t.reservations(order_id(first))==["sold"] and t.order_state(order_id(first))=="completed"

    toggle=t.create_sku("cancel-race",1)["sku_id"]
    c=t.counter("manual-race",toggle)
    answers=race(lambda:choice(lambda:t.cancel(c,"manual-cancel-racing",actor=clerk),{CONFLICT,VERSION}),
                 lambda:choice(lambda:t.payment(c,"manual-pay-racing"),{CONFLICT,VERSION}))
    assert sum(x[0] for x in answers)==1,answers
    released=answers[0][0]
    oid=order_id(c)
    assert t.order_state(oid)==("cancelled" if released else "completed")
    assert t.reservations(oid)==(["released"] if released else ["sold"])
    t.stock(toggle,(1,0,1) if released else (0,0,0))
    assert t.funds(oid)==((0,0) if released else (1,1))
    assert len(t.mov(toggle,"release"))+len(t.mov(toggle,"sale"))==1

    def waits(table, row=None):
        return int(sql(f"""
SELECT COUNT(DISTINCT w.REQUESTING_ENGINE_TRANSACTION_ID)
FROM performance_schema.data_lock_waits w
JOIN performance_schema.data_locks l
  ON l.ENGINE=w.ENGINE AND l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID
WHERE l.OBJECT_SCHEMA='newpet_dev' AND l.OBJECT_NAME='{table}'
  {"AND l.LOCK_DATA='"+str(int(row))+"'" if row is not None else ""}
""",admin=True))
    def hold(query, name):
        # One disposable CLI transaction; an advisory lock solely signals that the InnoDB lock
        # is established. Neither the backend nor the scanner consults the synchronization marker.
        sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ; START TRANSACTION; "+query+";"
            f"SELECT GET_LOCK('{name}',0); SELECT SLEEP(9); COMMIT; SELECT RELEASE_LOCK('{name}');")
    def held(name):
        eventually(lambda:sql(f"SELECT IS_USED_LOCK('{name}')"),lambda v:v!="NULL","test gate never acquired",4)

    lost_sku=t.create_sku("expiry-wins",1)["sku_id"]
    lost=t.counter("expired-concurrent",lost_sku)
    lid=order_id(lost)
    retime(lost,3000)
    with ThreadPoolExecutor(2) as pool:
        gate=pool.submit(hold,f"SELECT order_id FROM consumption_order WHERE order_id={int(lid)} FOR UPDATE","m31b-gate-expired")
        held("m31b-gate-expired")
        attempt=pool.submit(lambda:choice(lambda:t.payment(lost,"pay-after-wait",actor=clerk),{CONFLICT,VERSION}))
        eventually(lambda:waits("consumption_order",lid),lambda n:n>=2,
                   "payment and real expiry scanner never concurrently waited on the original order",8)
        gate.result(timeout=13)
        assert attempt.result(timeout=8)[0] is False
    eventually(lambda:t.order_state(lid),lambda q:q=="expired","expiry did not finalize the waiting order")
    t.stock(lost_sku,(1,0,1));assert t.reservations(lid)==["released"] and t.funds(lid)==(0,0)
    assert len(t.mov(lost_sku,"release"))==1 and t.mov(lost_sku,"sale")==[]

    win_sku=t.create_sku("payment-wins",1)["sku_id"]
    ready=t.counter("paid-concurrent",win_sku)
    wid=order_id(ready);sid=int(ready["settlements"][0]["settlement_id"])
    # Payment can execute its real checks, allocation and stock writes before cutoff, yet remain
    # uncommitted because of a gap lock at its final outbox insert. The real scanner sees a stale held
    # candidate after cutoff, waits on this same order, and must recheck after payment commits.
    with ThreadPoolExecutor(2) as pool:
        gate=pool.submit(hold,"SELECT outbox_event_id FROM outbox_event FORCE INDEX(uq_business_event) "
                         f"WHERE stable_event_key=CAST('payment.initial:{sid}' AS BINARY) FOR UPDATE","m31b-gate-paid")
        held("m31b-gate-paid")
        retime(ready,3200)
        paying=pool.submit(t.payment,ready,"hold-outbox-pay",actor=clerk)
        eventually(lambda:waits("outbox_event"),lambda n:n>=1,
                   "payment never blocked at its final outbox insert",4)
        eventually(lambda:waits("consumption_order",wid),lambda n:n>=1,
                   "expiry scanner did not queue behind the original payment transaction",7)
        gate.result(timeout=13)
        receipt=paying.result(timeout=8)
    assert t.payment(ready,"hold-outbox-pay",actor=clerk)==receipt
    t.stock(win_sku,(0,0,0));assert t.reservations(wid)==["sold"] and t.funds(wid)==(1,1)
    assert t.mov(win_sku,"sale")==[(1,1,-1,-1,0,0)] and t.mov(win_sku,"release")==[]
    sleep(1.5)  # Several accelerated scans, not a second call to the service.
    assert t.order_state(wid)=="completed" and t.order_state(lid)=="expired"
    assert len(t.mov(lost_sku,"release"))==len(t.mov(win_sku,"sale"))==1
    for event_type,oid in (("product.expire",lid),("payment.initial",wid)):
        assert sql(f"SELECT COUNT(*) FROM outbox_event WHERE event_type='{event_type}' AND subject_id='{int(oid)}'")=="1"
    assert sql(f"SELECT COUNT(*) FROM audit_log WHERE action_key='product.expire' AND object_id='{int(lid)}'")=="1"
    assert sql(f"SELECT COUNT(*) FROM audit_log WHERE action_key='product.expire' AND object_id='{int(wid)}'")=="0"
    print("PASS 2/6/12/48 hours, NULL no-auto, immutable hold, automatic scan and observed InnoDB wait overlaps: paid wins and expiry wins once, plus manual cancellation race",flush=True)


def prepare_vue(base, sql):
    t=Shop(base,sql)
    freezer=t.create_sku("Vue freezer",5)
    companion=t.create_sku("Vue companion",8)
    t.create_sku("Vue hidden",5,enabled=False)
    other,_=t.other()
    # Imported store records may share a mobile; the live create API rejects a duplicate,
    # so model legacy ambiguity in this disposable fixture instead of weakening that API.
    sql("""INSERT INTO store_customer(store_id,customer_name,customer_contact_mobile,customer_contact_wechat,binding_state,created_at)
VALUES(910001,'Second mobile match','+8619900000001',NULL,'unbound',UTC_TIMESTAMP(3)),
      (910001,'19900000001',NULL,'19900000001','unbound',UTC_TIMESTAMP(3))""")
    # Three genuine reserved counter orders. Two share the exact expiry; the third has no auto-expiry.
    due=[t.counter("vue-same-due-"+str(i),companion["sku_id"]) for i in range(2)]
    ids=",".join(str(int(order_id(q))) for q in due)
    sql(f"SET @fixed=UTC_TIMESTAMP(3)+INTERVAL 5 HOUR;"
        f"UPDATE consumption_order SET order_hold_expires_at=@fixed WHERE order_id IN ({ids});"
        f"UPDATE inventory_reservation SET expires_at=@fixed WHERE order_id IN ({ids})")
    earlier=int(order_id(t.counter("vue-earlier-due",companion["sku_id"])))
    sql(f"SET @fixed=UTC_TIMESTAMP(3)+INTERVAL 2 HOUR;"
        f"UPDATE consumption_order SET order_hold_expires_at=@fixed WHERE order_id={earlier};"
        f"UPDATE inventory_reservation SET expires_at=@fixed WHERE order_id={earlier}")
    sql(f"UPDATE store SET product_hold_rule=JSON_OBJECT('kind','never') WHERE store_id={STORE}")
    t.counter("vue-no-deadline",companion["sku_id"],amount="0.00")
    sold=t.counter("vue-history",companion["sku_id"])
    t.payment(sold,"vue-history-pay")
    # Force a second API page with local synthetic requests. Each row follows the same V001
    # invariants as a customer-submitted product line, and none is confirmed/reserved.
    sku=int(freezer["sku_id"])
    sql("\n".join(f"""INSERT INTO consumption_order(store_id,customer_id,order_type,order_status,source_channel,occurred_at,created_at)
VALUES({STORE},910001,'product','requested','miniapp',UTC_TIMESTAMP(3),'2025-01-01 00:00:{i:02d}.000');
SET @order=LAST_INSERT_ID();
INSERT INTO consumption_order_item(store_id,order_id,customer_id,sku_id,item_kind,requested_quantity,item_original_unit_price,item_snapshot)
VALUES({STORE},@order,910001,{sku},'product',1,10,JSON_OBJECT('item_name','fixture paging'));""" for i in range(51)))


if __name__=="__main__":
    import os
    phase=os.environ.get("M31B_SEGMENT")
    valid_phases={None,"core","waiver","expiry","vue"}
    if phase not in valid_phases:
        raise SystemExit("M31B_SEGMENT must be unset or core, waiver, expiry, vue")
    if phase in (None,"core"): main(core,None,server_env=SCANNER_OFF)
    if phase in (None,"waiver"): main(waiver,None,server_env=SCANNER_OFF)
    if phase in (None,"expiry"): main(expiry,None,server_env=SCANNER_OFF,server_control=True)
    if phase in (None,"vue"): main(prepare_vue,"verify_m3_1_b_clients.cjs")
    if phase is None:
        assert BATCH<=verified, BATCH-verified
        print("PASS 12/12 M3.1-B operations' success envelopes validated, and both real Vue miniapp flows",flush=True)
    else:
        print(f"SINGLE SEGMENT {phase}; not a full M3.1-B acceptance claim",flush=True)
