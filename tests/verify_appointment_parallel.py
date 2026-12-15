"""Two normal user bookings at an opening, distinct accounts, no real provider. Synthetic fixtures only."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import datetime,timezone,timedelta
import verify_k2 as k2

def check(base,sql):
    api=k2.http_client(base,set())
    t0=api("exchangeWeChat","POST","/auth/wechat/exchange",body={"wx_login_code":"local-customer"})["access_token"]
    ch=api("exchangeWeChat","POST","/auth/wechat/exchange",body={"wx_login_code":"local-new"})["challenge_token"]
    t1=api("verifyWeChatPhone","POST","/auth/wechat/phone",token=ch,body={"wx_phone_code":"local-new-phone"})["access_token"]
    p1=api("createOwnedPet","POST","/customer/pets",token=t1,body={"pet_name":"并发预约猫","pet_type":"cat","pet_breed":"短毛猫"},key="app02-new-pet",want=201)["pet_id"]
    ts=[t0,t1]
    pids=["910001",p1]
    uids=[api("getSessionContext","GET","/auth/session",token=t)["platform_user_id"] for t in ts]
    assert len(set(uids))==2
    start=(datetime.now(timezone(timedelta(hours=8)))+timedelta(days=2)).replace(hour=10,minute=17,second=0,microsecond=0)
    tables=["store_customer","store_pet","appointment","appointment_revision","appointment_revision_item",
            "audit_log","idempotency_record","outbox_event"]
    def counts(shop):
        return tuple(int(x) for x in sql('SELECT '+','.join(
          f"(SELECT COUNT(*) FROM {t} WHERE "+(
             "scope_kind='store' AND action_key='appointment.create' AND scope_id=" if t=="idempotency_record" else
             "action_key='appointment.create' AND store_id=" if t=="audit_log" else
             "event_type='appointment.create' AND store_id=" if t=="outbox_event" else "store_id=")+str(shop)+")"
          for t in tables)).split())
    # Fresh store customer and pet bindings distinguish the first-write gap from later retries.
    # Run six distinct-account pairs, then six same-account, same-key pairs.
    for i in range(12):
        shop=920001+i
        sql(f"""INSERT INTO store(store_id,merchant_id,store_name,store_address,registered_mobile,store_business_hours,store_temporary_closures,store_profile_activated_at,created_at)
          SELECT {shop},{shop},store_name,store_address,registered_mobile,store_business_hours,store_temporary_closures,store_profile_activated_at,created_at FROM store WHERE store_id=910001;
          INSERT INTO service_item(service_item_id,store_id,business_item_category,service_item_name,reference_price) VALUES({shop},{shop},'wash','wash',10.00)""")
        path=f"/customer/stores/{shop}/appointments"
        rendezvous=Barrier(2)
        same=i>=6
        def submit(w,parallel=True,closed=False):
            if same: w=0
            body={"appointment_type":"wash","requested_start_at":start.isoformat(),"items":[{"pet_id":pids[w],"service_item_id":str(shop)}]}
            key="app02-case-%d-%d-%s"%(i,w,"closed" if closed else "open")
            if parallel: rendezvous.wait(5)
            return api("createAppointment","POST",path,body=body,token=ts[w],key=key,
                       want=422 if closed else 201,error="STORE_NOT_OPEN" if closed else None)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(submit,[0,1]))
        assert all(r["appointment_status"]=="pending" for r in results)
        expected=1 if same else 2
        assert len({r["appointment_id"] for r in results})==expected
        assert counts(shop)==(expected,)*8
        for w,r in enumerate(results):
            assert submit(w,False)==r
        assert counts(shop)==(expected,)*8
        sql("UPDATE store SET store_temporary_closures=JSON_ARRAY(JSON_OBJECT('starts_at','%s','ends_at','%s')) WHERE store_id=%d"%((start-timedelta(minutes=5)).isoformat(),(start+timedelta(minutes=5)).isoformat(),shop))
        submit(0,False,True)
        assert counts(shop)==(expected,)*8
        assert sql(f"SELECT COUNT(*) FROM appointment WHERE store_id={shop} AND appointment_status='pending'")==str(expected)
    print("APP-02: 24 successful first requests, 24 identical replays, 12 closed-store refusals; eight tables agree.")


if __name__=="__main__":
    k2.main(check, client_probe=None)
