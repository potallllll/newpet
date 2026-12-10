"""Launch through the real booking endpoint; external transitions use real MySQL and memory-only replies."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Event
import time

from candidate_external_outbox import Admission, Candidate, FakeSender, Kind, Reply, RETRY_SECONDS
from verify_k2 import http_client

STORE=910001
CUST=910001
EVENT_TYPE="appointment.create"
CEND="/customer/stores/910001"
CHINA=timezone(timedelta(hours=8))


def until(f, predicate, label, seconds=14):
    limit=time.monotonic()+seconds
    while time.monotonic()<limit:
        v=f()
        if predicate(v):
            return v
        time.sleep(.14)
    raise AssertionError(label)


def exercise(base, open_db):
    api=http_client(base,set())
    auth=api("exchangeWeChat","POST","/auth/wechat/exchange",body={"wx_login_code":"local-customer"})
    actor={"token":auth["access_token"]}
    assert auth["context"]["platform_user_id"]==str(CUST)
    count=0

    def read(q,*args):
        cn=open_db()
        try:
            with cn.cursor() as cur:
                cur.execute(q,args)
                return cur.fetchall()
        finally:
            cn.close()

    def change(q,*args):
        cn=open_db()
        try:
            with cn.cursor() as cur:
                cur.execute(q,args)
                rid=cur.lastrowid
                assert cur.rowcount==1
            cn.commit()
            return rid
        finally:
            cn.close()

    def info(event):
        return read("""SELECT p.outbox_event_id,p.delivery_state parent,p.attempt_count p_attempt,p.lease_token pt,p.lease_until,
                            p.next_attempt_at,n.channel_delivery_id cid,n.channel_state child,n.attempt_count c_attempt,
                            n.send_token st,n.provider_dedup_key dedup,n.last_attempt_at,n.finished_at,n.outcome_code
                   FROM outbox_event p LEFT JOIN outbox_channel_delivery n ON n.outbox_event_id=p.outbox_event_id
                   WHERE p.outbox_event_id=%s""",event)[0]

    def station(event):
        return [str(x["message_id"]) for x in read("""SELECT message_id FROM in_app_message
               WHERE outbox_event_id=%s AND message_type=%s AND recipient_user_id=%s""",event,EVENT_TYPE,CUST)]

    def in_ui(mid):
        items=api("listOwnMessages","GET","/messages?store_id=910001&limit=50",**actor)["items"]
        return mid in {m["message_id"] for m in items}

    def clean_terminal(s,p,c):
        assert (s["parent"],s["child"])==(p,c), (s["parent"],s["child"])
        assert s["pt"] is None and s["st"] is None and s["lease_until"] is None and s["finished_at"] is not None

    def booked():
        nonlocal count
        count+=1
        anchor=(datetime.now(CHINA)+timedelta(days=2+count//4)).replace(hour=10+count%4,minute=15,second=0,microsecond=0)
        body={"appointment_type":"wash","requested_start_at":anchor.isoformat(),
              "items":[{"pet_id":"910001","service_item_id":"910001"}],"special_request":"synthetic channel regression"}
        appointment=api("createAppointment","POST",CEND+"/appointments",**actor,key=f"m42-v02-fixture-{count:03d}",body=body,want=201)
        aid=int(appointment["appointment_id"])
        rows=read("SELECT outbox_event_id FROM outbox_event WHERE store_id=%s AND event_type=%s AND subject_id=%s",
                  STORE,EVENT_TYPE,str(aid))
        assert len(rows)==1
        return rows[0]["outbox_event_id"],aid

    def delivered(eid):
        until(lambda:info(eid),lambda r:r["parent"]=="delivered","existing station worker did not deliver")
        m=station(eid)
        assert len(m)==1
        return m[0]

    def own(eid,*replies,jitter=None):
        g=FakeSender(replies)
        p=Admission(enabled=True,exact_grants={(eid,CUST)})
        return (Candidate(open_db,admission=p,sender=g,jitter=jitter),g,p)

    def due(event):
        # Time acceleration ONLY after measuring the scheduled real due value in the disposable DB.
        change("""UPDATE outbox_event SET next_attempt_at=UTC_TIMESTAMP(3)-INTERVAL 1 SECOND
                  WHERE outbox_event_id=%s AND delivery_state='pending' AND lease_token IS NULL""",event)

    def expired(event):
        change("""UPDATE outbox_event SET lease_until=UTC_TIMESTAMP(3)-INTERVAL 1 SECOND
                  WHERE outbox_event_id=%s AND delivery_state='leased'""",event)
    def echo(t,k=Kind.CONFIRMED):
        return Reply(t.event_id,t.recipient_id,t.key,k)

    # Create through the unchanged customer endpoint. Default-off and no adapter both keep work
    # visible via the unchanged messages endpoint even if a test grant is otherwise available.
    e0,a0=booked();e1,_=booked()
    closed_gw=FakeSender([Kind.CONFIRMED])
    closed=Candidate(open_db,sender=closed_gw)
    assert closed.admit(e0,CUST) is None and closed.run_once(e0) is None
    absent=Candidate(open_db,admission=Admission(True,{(e1,CUST)}))
    assert absent.admit(e1,CUST) is None and absent.run_once(e1) is None
    m0,m1=delivered(e0),delivered(e1)
    assert in_ui(m0) and in_ui(m1)
    assert info(e0)["cid"] is None and info(e1)["cid"] is None and not closed_gw.calls
    flaky,g,p=own(e0,Kind.CONFIRMED);g.ready=False
    assert flaky.admit(e0,CUST) is None and flaky.run_once(e0) is None
    assert info(e0)["cid"] is None and info(e0)["p_attempt"]==1 and not g.calls
    print("PASS 01 default-off, missing adapter and unavailable adapter create zero external child, attempts, or sends; live newly booked station rows visible",flush=True)

    # Controlled delayed event with the same real fact and an explicitly distinct fixture key.
    # No trust is added to the application or to real event generation.
    e2=change("""INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,
                 next_attempt_at,created_at) VALUES(%s,%s,%s,%s,JSON_OBJECT(),UTC_TIMESTAMP(3)+INTERVAL 2 HOUR,UTC_TIMESTAMP(3))""",
              STORE,b"m42-v02-station-first-fixture",EVENT_TYPE,str(a0))
    v2,g2,p2=own(e2,Kind.CONFIRMED)
    assert v2.admit(e2,CUST) is None and v2.run_once(e2) is None
    assert info(e2)["cid"] is None and not station(e2)
    due(e2)
    d2=delivered(e2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a,b=[f.result(timeout=12) for f in [pool.submit(v2.admit,e2,CUST),pool.submit(v2.admit,e2,CUST)]]
    assert a==b and a is not None
    assert info(e2)["parent"]=="pending" and info(e2)["child"]=="ready" and info(e2)["c_attempt"]==0
    assert station(e2)==[d2] and in_ui(d2)
    print("PASS 02 even when enabled, unprojected event remains entirely owned by station; checked post-projection handoff stays one row under racing admission",flush=True)

    inside=Event()
    let_finish=Event()
    def slow(t):
        # New SQL connection observes that the intent and two lease tokens committed before sender.
        rr=info(t.event_id)
        assert (rr["parent"],rr["child"],rr["pt"],rr["st"])==("leased","sending",t.parent_token,t.send_token)
        inside.set()
        assert let_finish.wait(12)
        return echo(t)
    g2.replies=[slow]
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(v2.run_once,e2)
        try:
            assert inside.wait(10)
            contender=Candidate(open_db,admission=p2,sender=g2)
            assert pool.submit(contender.run_once,e2).result(timeout=8) is None
        finally:
            let_finish.set()
        t2=first.result(timeout=12)
    assert t2 and len(g2.calls)==1 and v2.run_once(e2) is None
    clean_terminal(info(e2),"delivered","sent")
    assert station(e2)==[d2] and in_ui(d2)
    print("PASS 03 committed parent+child send intent first, separate connection saw it; two workers and restart can only call fake sender once",flush=True)

    # Create future tests through actual API; no replacement of product records or schemas.
    booked_cases=[booked() for _ in range(9)]
    events=[x[0] for x in booked_cases]
    mids={eid:delivered(eid) for eid in events}
    # Business facts from here on are read-only; only the isolated Outbox stages change.
    def facts():
        return read("CHECKSUM TABLE appointment,appointment_revision,appointment_revision_item,store_customer,platform_user,"
                    "consumption_order,order_settlement,payment_record,wallet_ledger,coupon_instance,audit_log,idempotency_record EXTENDED")
    # Some MySQL clients report headers with spaces; compare the complete raw dictionaries.
    snapshot=facts()
    assert len(snapshot)==12 and all(row["Checksum"] is not None for row in snapshot)

    e3=events[0];v3,g3,p3=own(e3,Kind.NOT_SENT)
    v3.admit(e3,CUST)
    first=v3.run_once(e3);r=info(e3)
    assert r["child"]=="retry" and r["parent"]=="pending" and r["c_attempt"]==1 and not r["pt"] and not r["st"]
    assert 5 <= (r["next_attempt_at"]-r["last_attempt_at"]).total_seconds() < 6
    assert v3.run_once(e3) is None and len(g3.calls)==1
    due(e3)
    second=v3._begin(e3);assert second and second.key==first.key and second.parent_token!=first.parent_token and second.send_token!=first.send_token
    rr=info(e3)
    for wrong in (first,replace(second,parent_token=b"old_parent_____"),replace(second,send_token=b"old_child_token"),
                  replace(second,recipient_id=910002),replace(second,attempt=100)):
        assert not v3._finish(wrong,echo(wrong)) and info(e3)==rr
    # Record the second owned fake dispatch with a deliberate no-extra claim path for the token test.
    assert v3._may_call(second)
    g3.replies=[Kind.CONFIRMED]
    assert v3._finish(second,g3.send(second))
    clean_terminal(info(e3),"delivered","sent")
    assert g3.calls==[first.key,first.key] and station(e3)==[mids[e3]]
    print("PASS 04 definite non-delivery schedules real due, reuses key only on allowed retry, both refreshed tokens required; all stale/wrong writes leave rows unchanged",flush=True)

    e4=events[1]
    def lost(t):
        raise TimeoutError("synthetic reply lost after the fake recorded the call")
    v4,g4,p4=own(e4,lost)
    v4.admit(e4,CUST)
    l=v4.run_once(e4);assert l
    clean_terminal(info(e4),"needs_review","needs_review")
    assert info(e4)["outcome_code"]=="fixture_unknown" and len(g4.calls)==1
    assert v4.run_once(e4) is None and not v4.recover(e4)
    assert in_ui(mids[e4]) and station(e4)==[mids[e4]]
    print("PASS 05 provider exception/ambiguous receipt moves to review, never automatic resend, original station notice still accessible",flush=True)

    e5=events[2]
    v5,g5,p5=own(e5,lambda t:replace(echo(t),key=b"x"*32))
    v5.admit(e5,CUST);v5.run_once(e5)
    clean_terminal(info(e5),"needs_review","needs_review")
    assert len(g5.calls)==1 and v5.run_once(e5) is None and in_ui(mids[e5])
    print("PASS 06 positive-looking receipt with a wrong correlation key cannot become a confirmed delivery",flush=True)

    e6=events[3];v6,g6,p6=own(e6,Kind.CONFIRMED)
    v6.admit(e6,CUST);crashed=v6._begin(e6);assert crashed and not g6.calls
    restarted=Candidate(open_db,admission=p6,sender=g6)
    assert not restarted.recover(e6) and restarted.run_once(e6) is None
    expired(e6)
    assert not v6._finish(crashed,echo(crashed))
    assert restarted.recover(e6)
    assert not restarted.recover(e6) and restarted.run_once(e6) is None
    assert not v6._finish(crashed,echo(crashed)) and not g6.calls
    clean_terminal(info(e6),"needs_review","needs_review")
    assert info(e6)["outcome_code"]=="fixture_expired_unknown" and in_ui(mids[e6])
    print("PASS 07 crash with committed sending intent: expiry, old-token acknowledgement rejection and review recovery; no fake resend",flush=True)

    e7=events[4];v7,g7,p7=own(e7,Kind.CONFIRMED)
    v7.admit(e7,CUST);p7.exact_grants.clear()
    assert v7.run_once(e7) is None and not g7.calls and info(e7)["c_attempt"]==0
    clean_terminal(info(e7),"delivered","skipped")
    e8=events[5];v8,g8,p8=own(e8,Kind.CONFIRMED)
    v8.admit(e8,CUST)
    change("UPDATE store SET store_status='deactivated' WHERE store_id=%s",STORE)
    try:
        assert v8.run_once(e8) is None and not g8.calls and info(e8)["c_attempt"]==0
        clean_terminal(info(e8),"delivered","skipped")
        assert not in_ui(mids[e8])
    finally:
        change("UPDATE store SET store_status='active' WHERE store_id=%s",STORE)
    assert in_ui(mids[e8])
    print("PASS 08 revoking the exact grant or current store eligibility after admission skips with zero sends/attempts; original visibility is still enforced",flush=True)

    e9=events[6];v9,g9,p9=own(e9,*([Kind.NOT_SENT]*8),jitter=lambda b:b//5)
    v9.admit(e9,CUST)
    for attempt in range(1,9):
        t=v9.run_once(e9);r=info(e9)
        assert t and r["c_attempt"]==attempt and len(g9.calls)==attempt
        if attempt<8:
            nominal=RETRY_SECONDS[attempt-1]
            got=(r["next_attempt_at"]-r["last_attempt_at"]).total_seconds()
            assert nominal+nominal//5<=got<nominal+nominal//5+1.5,(nominal,got)
            assert v9.run_once(e9) is None
            due(e9)
    clean_terminal(info(e9),"needs_review","needs_review")
    assert info(e9)["outcome_code"]=="fixture_budget_exhausted"
    assert len(set(g9.calls))==1 and v9.run_once(e9) is None and in_ui(mids[e9])
    print("PASS 09 all seven backoff intervals with bounded jitter plus eight-attempt budget, never re-enters a terminal event (only test clock for due advanced)",flush=True)

    e10=events[7];v10,g10,p10=own(e10,Kind.CONFIRMED)
    v10.admit(e10,CUST);p10.enabled=False
    ready=info(e10)
    assert v10.run_once(e10) is None and info(e10)==ready and not g10.calls
    assert v10.quiesce(e10) and not v10.quiesce(e10)
    clean_terminal(info(e10),"delivered","skipped")
    assert info(e10)["c_attempt"]==0 and in_ui(mids[e10])
    print("PASS 10 disabling after admission never starts a send; explicit owned ready drain skips with zero attempts and station unchanged",flush=True)

    e11=events[8]
    change("""INSERT INTO outbox_channel_delivery(outbox_event_id,recipient_user_id,channel_name,provider_dedup_key,
                channel_state,created_at) VALUES(%s,%s,'wechat_subscribe',%s,'ready',UTC_TIMESTAMP(3))""",e11,CUST,b"foreign-owner".ljust(32,b"."))
    v11,g11,p11=own(e11,Kind.CONFIRMED);a=info(e11)
    assert v11.admit(e11,CUST) is None and v11.run_once(e11) is None and not v11.recover(e11)
    p11.enabled=False
    assert not v11.quiesce(e11) and info(e11)==a and not g11.calls
    assert in_ui(mids[e11])
    print("PASS 11 foreign child key is not taken over, deleted, or resumed by this worker",flush=True)

    assert facts()==snapshot
    for e in [e0,e1,e2]+events:
        expect=m0 if e==e0 else m1 if e==e1 else d2 if e==e2 else mids[e]
        assert station(e)==[expect] and in_ui(expect)
    for e,a in booked_cases:
        original=api("getOwnAppointment","GET",CEND+"/appointments/"+str(a),**actor)
        assert original["appointment_id"]==str(a) and original["appointment_status"]=="pending"
    print("PASS 12 twelve business-table checksums equal; all original bookings and twelve station message IDs remain available in the real HTTP endpoint",flush=True)
