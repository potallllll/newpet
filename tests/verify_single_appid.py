"""Disposable V003 to V004 upgrade/restore and single-issuer HTTP acceptance. No existing server option."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from verify_k2 import main,http_client
from unified_login import identity

MONEY="SELECT CONCAT_WS(':',wallet_account_id,principal_balance,bonus_balance,row_version) FROM wallet_account ORDER BY wallet_account_id;"
MONEY+="SELECT CONCAT_WS(':',fact_id,principal_before,bonus_before,principal_delta,bonus_delta,principal_after,bonus_after) FROM wallet_ledger ORDER BY balance_ledger_id;"
FACTS=MONEY+"""SELECT CONCAT_WS(':',order_id,store_id,customer_id,order_status,order_amount_version) FROM consumption_order ORDER BY order_id;
 SELECT CONCAT_WS(':',platform_user_id,appid,openid) FROM wechat_binding ORDER BY platform_user_id,appid;
 SELECT CONCAT_WS(':',staff_id,store_id,platform_user_id,staff_role,staff_status,staff_session_generation) FROM staff ORDER BY staff_id;
 SELECT CONCAT_WS(':',active.store_id,active.staff_id,active.platform_user_id) FROM active_staff_membership active ORDER BY platform_user_id;
 SELECT CONCAT_WS(':',actor_type,actor_id,action_key,object_type,object_id,new_state) FROM audit_log ORDER BY audit_log_id;"""
VERS="SELECT GROUP_CONCAT(version ORDER BY installed_rank) FROM flyway_schema_history WHERE success;"

def upgrade(base,sql,start):
    assert sql(VERS)=="001,002,003"
    assert sql("SELECT COUNT(*) FROM information_schema.referential_constraints WHERE constraint_schema=DATABASE()")=="131"
    sql("""INSERT INTO wallet_account(wallet_account_id,store_id,customer_id,principal_balance,bonus_balance) VALUES(8001,910001,910001,27.15,2.30);
    INSERT INTO wallet_ledger(store_id,wallet_account_id,event_kind,fact_id,principal_before,bonus_before,principal_delta,bonus_delta,occurred_at,created_at)
    VALUES(910001,8001,'recharge',87,0,0,27.15,2.30,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3));
    INSERT INTO consumption_order(order_id,store_id,customer_id,order_type,order_status,source_channel,occurred_at,created_at)
    VALUES(88001,910001,910001,'product','open','fixture',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3));
    INSERT INTO audit_log(actor_type,actor_id,action_key,object_type,object_id,new_state,related_request_id,audit_created_at)
    VALUES('owner',910002,'fixture.upgrade','wallet_account','8001',JSON_OBJECT('balance','27.15'),'fixture-request',UTC_TIMESTAMP(3));
    INSERT INTO auth_miniapp_session(token_digest,appid,app_audience,platform_user_id,auth_version,session_epoch,issued_at,idle_expires_at,hard_expires_at)
    SELECT UNHEX(REPEAT('7a',32)),appid,'staff',910002,1,UNHEX(REPEAT('ab',16)),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 2 HOUR,UTC_TIMESTAMP(3)+INTERVAL 12 HOUR FROM auth_wechat_app WHERE app_audience='staff';
    """)
    facts=sql(FACTS); checks=sql("SELECT CONCAT_WS(':',version,checksum) FROM flyway_schema_history WHERE success ORDER BY installed_rank")
    backup=sql.snapshot().decode("utf8"); assert "CREATE TABLE" in backup
    start(overrides={"SPRING_FLYWAY_TARGET":"4"})
    assert sql(VERS)=="001,002,003,004"
    assert sql("SELECT CONCAT_WS(':',version,checksum) FROM flyway_schema_history WHERE success AND installed_rank<=3 ORDER BY installed_rank")==checks
    assert sql(FACTS)==facts
    assert sql("SELECT COUNT(*) FROM auth_miniapp_issuer")=="0"
    assert sql("SELECT COUNT(*) FROM auth_miniapp_session WHERE revoked_at IS NOT NULL")=="1"
    # Restore into another schema INSIDE the same fresh test process, never over the upgraded schema.
    sql("CREATE DATABASE newpet_restore_fixture; USE newpet_restore_fixture;\n"+backup,admin=True)
    assert sql("USE newpet_restore_fixture;"+VERS,admin=True)=="001,002,003"
    assert sql("USE newpet_restore_fixture;"+FACTS,admin=True)==facts
    assert sql("SELECT COUNT(*) FROM information_schema.referential_constraints WHERE constraint_schema='newpet_restore_fixture'",admin=True)=="131"
    print("PASS V003 historical dual bindings, staff, order, wallet, ledger, audit; V004 preserved all originals/checksums, revoked old session, created no issuer; full backup independently restored in sibling fixture.")

def fresh(base,sql):
    api=http_client(base,set())
    assert sql(VERS)=="001,002,003,004,005,006,007"
    assert sql("SELECT COUNT(*) FROM auth_miniapp_issuer")=="1"
    assert sql("SELECT COUNT(DISTINCT appid) FROM wechat_binding")=="1"
    api("listPublicStores","GET","/stores")
    api("exchangeWeChat","POST","/auth/wechat/exchange",audience="staff",body={"wx_login_code":"local-owner"},want=403,error="APP_AUDIENCE_MISMATCH")
    c=identity(api,'customer','customer'); owner=identity(api,'owner','customer')
    switch="/auth/session/switch"
    def rotate(actor,target,**kw):return api("switchSessionContext","POST",switch,**actor,body={"target_context":target},**kw)
    rotate(c,'staff',want=403,error="ACTION_FORBIDDEN")
    api("getStaffWorkbench","GET","/staff/workbench",**owner,want=403,error="APP_AUDIENCE_MISMATCH")
    barrier=Barrier(2)
    def racing(_):
        barrier.wait()
        try:return rotate(owner,"staff")
        except AssertionError as e:
            assert e.args[0]==("switchSessionContext",401,"SESSION_REVOKED",200),e
            return None
    with ThreadPoolExecutor(max_workers=2) as ex:apps=list(ex.map(racing,range(2)))
    assert sum(bool(x) for x in apps)==1
    staff=dict(audience="staff",token=next(x for x in apps if x)["access_token"])
    assert api("getSessionContext","GET","/auth/session",**staff)["platform_user_id"]=="910002"
    api("getSessionContext","GET","/auth/session",**owner,want=401,error="SESSION_REVOKED")
    api("listOwnedPets","GET","/customer/pets",**staff,want=403,error="APP_AUDIENCE_MISMATCH")
    returned=rotate(staff,"customer")
    api("getStaffWorkbench","GET","/staff/workbench",**staff,want=401,error="SESSION_REVOKED")
    assert returned["context"]["platform_user_id"]=="910002"
    # Generate a real appointment/outbox event for the native-page notification probe.
    from datetime import datetime,timedelta,timezone
    from time import monotonic,sleep
    slot=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=3)).replace(hour=10,minute=25,second=0,microsecond=0)
    api("createAppointment","POST","/customer/stores/910001/appointments",**c,key="single-notice-fixture-01",want=201,
        body={"appointment_type":"wash","requested_start_at":slot.isoformat(),"items":[{"pet_id":"910001","service_item_id":"910001"}]})
    until=monotonic()+20
    while sql("SELECT COUNT(*) FROM in_app_message WHERE recipient_user_id=910002 AND message_type='staff.appointment.create'")=="0":
        if monotonic()>until:raise AssertionError("missing real staff appointment notification")
        sleep(.15)
    print("PASS guest, customer, owner and context rotation: concurrent consume once, old token revoked, stale workbench cannot read, personal identity preserved.")
def product_targets(base,sql):
    api=http_client(base,set())
    staff=identity(api,"owner","staff")
    # Disposable public product targets. Use actual staff API, including inventory,
    # rather than fake DTOs; the Vue client will close one listing during login.
    category=api("createStoreProductCategory","POST","/staff/product-categories",**staff,
        key="qa2-target-category",want=201,body={"product_category_name":"QA2 target catalogue","product_category_sort_order":5})
    products=[]
    for name in ("QA2 Original Detail","QA2 Alternate Detail"):
        item=api("createStoreProduct","POST","/staff/products",**staff,key="qa2-product-"+name.split()[1],want=201,
            body={"product_category_id":category["product_category_id"],"product_name":name,"sale_price":"10.00",
                  "product_enabled":True,"is_recommended":True,"product_description":"Disposable public detail"})
        products.append(item)
    lot=api("startStockIntake","POST","/staff/stock-intakes",**staff,key="qa2-intake-target",want=201,
        body={"stock_intake_method":"manual"})
    api("postStockIntake","POST","/staff/stock-intakes/"+lot["stock_intake_id"]+"/post",**staff,key="qa2-post-target",
        body={"stock_intake_row_version":lot["stock_intake_row_version"],
              "items":[{"sku_id":p["sku_id"],"stock_intake_quantity":10} for p in products]})
    founder=identity(api,"founder","customer")
    api("registerOwnerStore","POST","/owner/store",**founder,key="qa2-alternate-store",want=201,
        body={"store_name":"QA2 alternate public store","store_address":"Local fixture only"})
    # Explicit verification of fixture visibility before launching the Vue probes.
    items=api("listPublicProducts","GET","/stores/910001/products")["items"]
    assert {p["product_name"] for p in items}>={"QA2 Original Detail","QA2 Alternate Detail"}

if __name__=="__main__":
    main(upgrade,None,server_control=True,server_env={"SPRING_FLYWAY_TARGET":"3"})
    main(fresh,"verify_single_appid_ui.cjs")
    # Separate public-IP rate limit buckets by using genuinely distinct
    # disposable servers/databases/Redis instances, not changing production policy.
    main(product_targets,"verify_single_appid_product_primary.cjs")
    main(product_targets,"verify_single_appid_product_cancellation.cjs")
