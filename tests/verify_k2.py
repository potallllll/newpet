"""K2 HTTP contract and transaction probes. The main entry creates its own disposable Compose project."""
import argparse
from collections import deque
import concurrent.futures
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator, FormatChecker
from fixture_teardown import OwnedChild, cleanup_scope, cleanup_steps

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "contracts/openapi.batch-a.json").read_bytes())
OPS = {o["operationId"]: o for path in SPEC["paths"].values() for o in path.values() if "operationId" in o}
REQUEST_ID_PATTERN = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
DEPENDENCY_DIAGNOSTIC = re.compile(
    rf"Dependency unavailable: request_id={REQUEST_ID_PATTERN}, status=503, "
    r"exception_type=[A-Za-z_$][A-Za-z0-9_$]{0,95}, sql_state=(?:[0-9A-Z]{5}|none), "
    r"vendor_code=(?:-?[0-9]{1,10}|none)$"
)


def print_dependency_diagnostics(log_path):
    # Emit only bounded classifications before the fixture removes its logs.
    diagnostics = deque(maxlen=20)
    try:
        with log_path.open(encoding="utf-8", errors="replace") as log:
            for line in log:
                match = DEPENDENCY_DIAGNOSTIC.search(line.rstrip("\r\n"))
                if match:
                    diagnostics.append(match.group(0))
    except OSError:
        return
    for line in diagnostics:
        print(line, flush=True)


def http_client(base, seen):

    def api(op, method, path, *, audience="customer", token=None, body=None, key=None, want=200, error=None, inspect_headers=None, transport_patch=False):
        headers = {"X-Miniapp-Client": audience, "Content-Type": "application/json"}
        if transport_patch:
            assert method == "PATCH"
            headers["X-HTTP-Method-Override"] = "PATCH"
            method = "POST"
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        req = Request(base + path, method=method, headers=headers,
                      data=json.dumps(body).encode() if body is not None else None)
        try:
            result = urlopen(req, timeout=15)
        except HTTPError as exc:
            result = exc
        with result:
            status = result.status
            if status==204 and want==204:
                assert result.read()==b"" and result.headers["X-Request-ID"]
                assert "no-store" in result.headers["Cache-Control"]
                if inspect_headers: inspect_headers(result.headers)
                seen.add(op)
                return None
            packet = json.load(result)
            if status != want:
                mismatch = AssertionError((op, status, packet.get("code"), want))
                request_id = packet.get("request_id")
                if (status == 503 and isinstance(request_id, str)
                        and request_id == result.headers.get("X-Request-ID")
                        and re.fullmatch(REQUEST_ID_PATTERN, request_id)):
                    note = f"Unexpected dependency response request_id={request_id}"
                    add_note = getattr(mismatch, "add_note", None)
                    if callable(add_note):
                        add_note(note)
                    else:  # Python < 3.11: preserve the original AssertionError and the matching request ID.
                        print(note, file=sys.stderr, flush=True)
                raise mismatch
            assert result.headers["X-Request-ID"] == packet["request_id"]
            assert "no-store" in result.headers["Cache-Control"]
            if inspect_headers:
                inspect_headers(result.headers)
            if error:
                assert packet["code"] == error and result.headers.get_content_type() == "application/problem+json", (op,packet)
                Draft202012Validator(SPEC["components"]["schemas"]["Problem"],
                                     format_checker=FormatChecker()).validate(packet)
                return packet
            schema = OPS[op]["responses"][str(want)]["content"]["application/json"]["schema"]
            Draft202012Validator({"components": SPEC["components"], **schema},
                                 format_checker=FormatChecker()).validate(packet)
            seen.add(op)
            return packet["data"]

    return api


def exercise(base, sql):
    seen = set()
    api = http_client(base, seen)

    def exchange(who, audience="customer"):
        from unified_login import exchange as login, select_context
        return select_context(api,login(api,who),audience)[0]

    def verify_phone(challenge, code, **extra):
        return api("verifyWeChatPhone", "POST", "/auth/wechat/phone", token=challenge, body={"wx_phone_code":code}, **extra)

    def session(token, aud="customer", **extra):
        return api("getSessionContext", "GET", "/auth/session", token=token, audience=aud, **extra)

    customer = exchange("customer")["access_token"]
    staff = exchange("owner", "staff")["access_token"]
    assert session(customer)["staff_context"] is None
    assert session(staff, "staff")["staff_context"]["store_id"] == "910001"
    session(staff, want=403, error="APP_AUDIENCE_MISMATCH")
    phone_challenge = exchange("new")["access_token"]
    newcomer = verify_phone(phone_challenge,"local-new-phone")["access_token"]
    verify_phone(phone_challenge,"local-new-phone",want=401,error="SESSION_REVOKED")
    assert session(newcomer)["platform_user_id"] != session(customer)["platform_user_id"]
    conflict = verify_phone(exchange("conflict")["access_token"],"local-conflict-phone")
    assert conflict["state"] == "rebind_required"
    session(conflict["challenge_token"],want=401,error="SESSION_REVOKED")
    print("PASS authentication, phone validation, single-use challenges, rebind prompt and cold session",flush=True)

    store = "/stores/910001"
    assert api("listPublicStores","GET","/stores")["items"][0]["store_id"] == "910001"
    assert api("getPublicStore","GET",store)["store_name"]
    service = api("listPublicAppointmentServices","GET",store+"/appointment-services?limit=1")
    cursor = service["next_cursor"]
    assert cursor and api("listPublicAppointmentServices","GET",store+"/appointment-services?limit=1&cursor="+cursor)["items"][0]["service_item_id"] != service["items"][0]["service_item_id"]
    api("listOwnedPets","GET","/customer/pets?cursor="+cursor,token=customer,want=400,error="INVALID_REQUEST")
    pet_body={"pet_name":"K2审核宠物","pet_type":"cat","pet_breed":"短毛猫"}
    pet = api("createOwnedPet","POST","/customer/pets",token=customer,
              body={**pet_body,"pet_birth_date":None,"pet_sex":None},key="k2-pet-test",want=201)
    assert api("createOwnedPet","POST","/customer/pets",token=customer,body=pet_body,key="k2-pet-test",want=201)==pet
    api("createOwnedPet","POST","/customer/pets",token=customer,body={**pet_body,"pet_name":"另一次"},key="k2-pet-test",want=409,error="IDEMPOTENCY_CONFLICT")
    assert pet["pet_id"] in {p["pet_id"] for p in api("listOwnedPets","GET","/customer/pets",token=customer)["items"]}
    assert not api("listOwnedPets","GET","/customer/pets",token=newcomer)["items"]
    new_pet=api("createOwnedPet","POST","/customer/pets",token=newcomer,body=pet_body,key="k2-pet-test",want=201)
    assert new_pet["pet_id"] != pet["pet_id"]
    print("PASS directory whitelist, service pagination, own pets, deduplicated create",flush=True)

    china=timezone(timedelta(hours=8))
    start=(datetime.now(china)+timedelta(days=2)).replace(hour=10,minute=17,second=0,microsecond=0)
    body={"appointment_type":"wash","requested_start_at":start.isoformat(),"special_request":"请留意左耳",
          "items":[{"pet_id":"910001","service_item_id":"910001"},{"pet_id":pet["pet_id"],"service_item_id":"910002"}]}
    def submit(key, data=body, who=customer, **extra):
        return api("createAppointment","POST","/customer"+store+"/appointments",token=who,body=data,key=key,**extra)
    original=submit("k2-order-test",want=201)
    assert original["appointment_status"]=="pending" and len(original["items"])==2
    assert original==submit("k2-order-test",want=201)
    submit("k2-foreign-test",who=newcomer,want=404,error="NOT_FOUND")
    submit("k2-items-test",{**body,"items":[body["items"][0],{"pet_id":"999999","service_item_id":"910001"}]},want=404,error="NOT_FOUND")
    submit("k2-hours-test",{**body,"requested_start_at":start.replace(hour=3).isoformat()},want=422,error="STORE_NOT_OPEN")
    assert sql("SELECT COUNT(*) FROM appointment")=="1"
    own="/customer"+store+"/appointments/"+original["appointment_id"]
    staff_path="/staff/appointments/"+original["appointment_id"]
    api("getOwnAppointment","GET",own,token=newcomer,want=404,error="NOT_FOUND")
    api("getOwnAppointment","GET",own.replace("stores/910001","stores/999999"),token=customer,want=404,error="NOT_FOUND")
    api("listStaffAppointments","GET","/staff/appointments",token=customer,want=403,error="APP_AUDIENCE_MISMATCH")
    params={"audience":"staff","token":staff}
    assert api("getOwnAppointment","GET",own,token=customer)["special_request"]==body["special_request"]
    summary=api("listStaffAppointments","GET","/staff/appointments?view=pending",**params)["items"][0]
    detail=api("getStaffAppointment","GET",staff_path,**params)
    assert "customer_contact_mobile" not in summary and detail["customer_contact_mobile"]
    assert len(detail["items"])==2 and detail["special_request"]==body["special_request"]
    def confirm(key,version="1",**extra):
        return api("confirmAppointment","POST",staff_path+"/confirm",**params,key=key,body={"appointment_version":version},**extra)
    confirm("k2-stale-test","9",want=409,error="VERSION_CONFLICT")
    sql("UPDATE store SET store_temporary_closures=JSON_ARRAY(JSON_OBJECT('starts_at','%s','ends_at','%s')) WHERE store_id=910001"
        % ((start-timedelta(minutes=5)).isoformat(),(start+timedelta(minutes=5)).isoformat()))
    confirm("k2-closed-test",want=422,error="STORE_NOT_OPEN")
    sql("UPDATE store SET store_temporary_closures=JSON_ARRAY() WHERE store_id=910001")
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        replies=list(pool.map(confirm,["k2-confirm-test"]*2))
    assert replies[0]==replies[1] and replies[0]["appointment_status"]=="confirmed"
    assert submit("k2-order-test",want=201)==original
    assert api("getOwnAppointment","GET",own,token=customer)["appointment_version"]=="2"
    assert not api("listStaffAppointments","GET","/staff/appointments?view=pending",**params)["items"]
    slots=api("listStaffAppointments","GET","/staff/appointments?view=day_slots&business_date="+start.date().isoformat(),**params)
    assert slots["items"][0]["appointment_status"]=="confirmed"
    confirm("k2-another-key",want=409,error="VERSION_CONFLICT")
    assert sql("SELECT COUNT(*) FROM outbox_event WHERE event_type='appointment.confirm'")=="1"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='appointment.confirm'")=="1"
    assert sql("SELECT COUNT(*) FROM consumption_order")=="0"
    boarding={**body,"appointment_type":"boarding","boarding_checkout_at":(start+timedelta(days=1)).isoformat(),
              "items":[{"pet_id":pet["pet_id"]}]}
    boarded = submit("k2-boarding-test", {**boarding, "special_request": None,
                     "items": [{"pet_id": pet["pet_id"], "service_item_id": None}]}, want=201)
    assert boarded["appointment_type"] == "boarding"
    nullable_wash = {**body, "special_request": None, "boarding_checkout_at": None}
    wash = submit("k2-wash-nulls", nullable_wash, want=201)
    assert wash["boarding_checkout_at"] is None
    wash_detail = api("getOwnAppointment", "GET", "/customer" + store + "/appointments/" + wash["appointment_id"], token=customer)
    assert wash_detail["special_request"] is None
    submit("k2-wash-null-id", {**body, "items": [{"pet_id": pet["pet_id"], "service_item_id": None}]},
           want=400, error="INVALID_REQUEST")
    submit("k2-boarding-null-end", {**boarding, "boarding_checkout_at": None}, want=400, error="INVALID_REQUEST")
    print("PASS explicit null on all five optional fields (HTTP 201); required checkout and service ID still reject null", flush=True)

    # Same start and creation millisecond: numeric appointment ID breaks the tie.
    third = submit("k2-paging-third", nullable_wash, want=201)
    later = submit("k2-paging-later", {**body, "requested_start_at": (start + timedelta(hours=1)).isoformat()}, want=201)
    ordered_ids = [booking["appointment_id"] for booking in (boarded, wash, third, later)]
    sql("UPDATE appointment SET created_at=TIMESTAMP(UTC_DATE()-INTERVAL 2 DAY, '00:00:00.123') WHERE appointment_id IN ("
        + ",".join(ordered_ids) + ")")

    def page(view, size, cursor=None):
        path = f"/staff/appointments?view={view}&limit={size}"
        if cursor:
            path += "&cursor=" + cursor
        return api("listStaffAppointments", "GET", path, **params)

    first = page("pending", 1)
    assert [row["appointment_id"] for row in first["items"]] == ordered_ids[:1] and first["next_cursor"]
    def paging_confirm(why, **expected):
        return api("confirmAppointment", "POST", "/staff/appointments/" + ordered_ids[0] + "/confirm", **params,
                   key="k2-paging-confirm", body={"appointment_version": boarded["appointment_version"],
                   "audit_reason": why}, **expected)
    # OpenAPI length counts code points, not UTF-16 units. Keep interior spaces intact.
    note = "🐾" * 250 + "核\u00a0对"
    paging_confirm(note + "123", want=400, error="INVALID_REQUEST")
    assert paging_confirm("\ufeff" + note + "\u2007") == paging_confirm(note)
    assert sql("SELECT HEX(audit_reason) FROM audit_log WHERE action_key='appointment.confirm' AND object_id="
               + ordered_ids[0]) == note.encode().hex().upper()
    remaining = page("pending", 3, first["next_cursor"])
    assert [row["appointment_id"] for row in remaining["items"]] == ordered_ids[1:]
    assert remaining["next_cursor"] is None
    # History reverses the primary time only: later first, ties still ascend by ID.
    sql("UPDATE appointment SET requested_start_at=TIMESTAMPADD(HOUR, IF(appointment_id=" + ordered_ids[-1]
        + ", 1, 0), TIMESTAMP(UTC_DATE()-INTERVAL 1 DAY, '10:00:00.123')) WHERE appointment_id IN ("
        + ",".join(ordered_ids[1:]) + ")")
    history = page("history", 1)
    for index, expected in enumerate((ordered_ids[3], ordered_ids[1], ordered_ids[2])):
        assert [row["appointment_id"] for row in history["items"]] == [expected]
        if index < 2:
            assert history["next_cursor"]
            history = page("history", 1, history["next_cursor"])
    assert history["next_cursor"] is None
    print("PASS page 2 survives confirmed anchor; mixed-direction history pagination preserves millisecond ties", flush=True)
    sql("""INSERT INTO store(merchant_id,store_name,store_address,registered_mobile,store_profile_activated_at,
         store_business_hours,store_temporary_closures,created_at)
         SELECT merchant_id+1,'Second test store',store_address,registered_mobile,created_at,store_business_hours,
         JSON_ARRAY(),created_at FROM store WHERE store_id=910001""")
    other_store=sql("SELECT store_id FROM store WHERE merchant_id=910002")
    other_booking=api("createAppointment","POST",f"/customer/stores/{other_store}/appointments",token=newcomer,
                      body={**boarding,"items":[{"pet_id":new_pet["pet_id"]}]},key="k2-another-store",want=201)
    hidden="/staff/appointments/"+other_booking["appointment_id"]
    api("getStaffAppointment","GET",hidden,**params,want=404,error="NOT_FOUND")
    api("confirmAppointment","POST",hidden+"/confirm",**params,body={"appointment_version":"1"},key="k2-not-here",want=404,error="NOT_FOUND")
    assert sql("SELECT COUNT(*) FROM store_customer WHERE store_id="+other_store)=="1"
    sql("UPDATE appointment SET requested_start_at=UTC_TIMESTAMP(3)-INTERVAL 1 MINUTE WHERE appointment_id="+other_booking["appointment_id"])
    expired=api("getOwnAppointment","GET",f"/customer/stores/{other_store}/appointments/"+other_booking["appointment_id"],token=newcomer)
    assert expired["appointment_status"]=="expired" and expired["appointment_version"]=="2"
    assert sql("SELECT revision_status FROM appointment_revision WHERE appointment_id="+other_booking["appointment_id"])=="expired"
    print("PASS multi-pet reservation, tenant and owner scope, business hours, retry, concurrent confirmation and customer readback",flush=True)

    check_first_bookings(api, sql, start, (customer, "910001"), (newcomer, new_pet["pet_id"]))

    sql("UPDATE staff SET staff_status='disabled',staff_session_generation=staff_session_generation+1 WHERE staff_id=910001")
    session(staff,"staff",want=401,error="SESSION_REVOKED")
    sql("UPDATE staff SET staff_status='active',staff_session_generation=staff_session_generation+1 WHERE staff_id=910001")
    session(staff,"staff",want=401,error="SESSION_REVOKED")
    restored=exchange("owner","staff")["access_token"]
    assert session(restored,"staff")["staff_context"]
    sql("UPDATE store SET store_status='deactivated',store_staff_session_generation=store_staff_session_generation+1 WHERE store_id=910001")
    session(restored,"staff",want=401,error="SESSION_REVOKED")
    sql("UPDATE store SET store_status='active',store_staff_session_generation=store_staff_session_generation+1 WHERE store_id=910001")
    session(restored,"staff",want=401,error="SESSION_REVOKED")
    # Preserve the migration's ordered cutoff constraints while placing the synthetic session in the past.
    sql("UPDATE auth_miniapp_session SET issued_at=UTC_TIMESTAMP(3)-INTERVAL 13 HOUR,"
        "idle_expires_at=UTC_TIMESTAMP(3)-INTERVAL 11 HOUR,hard_expires_at=UTC_TIMESTAMP(3)-INTERVAL 1 HOUR "
        "WHERE token_digest=UNHEX('%s')" % hashlib.sha256(customer.encode()).hexdigest())
    session(customer,want=401,error="SESSION_REVOKED")
    assert len(seen)==14 and "switchSessionContext" in seen, sorted(seen)
    print("PASS disabled / restored staff, expired token; 14/14 operation responses validated",flush=True)


def check_first_bookings(api, sql, start, first, second):
    """APP-02: first submissions must succeed; same-key replays cannot mask a failed first call."""
    for shop, entrants in ((920001, (first, second)), (920002, (first, first))):
        sql(f"""INSERT INTO store(store_id,merchant_id,store_name,store_address,registered_mobile,
                store_business_hours,store_temporary_closures,store_profile_activated_at,created_at)
                SELECT {shop},{shop},store_name,store_address,registered_mobile,store_business_hours,
                       JSON_ARRAY(),store_profile_activated_at,created_at FROM store WHERE store_id=910001;
                INSERT INTO service_item(service_item_id,store_id,business_item_category,service_item_name,reference_price)
                VALUES({shop},{shop},'wash','APP-02',10.00)""")
        path = f"/customer/stores/{shop}/appointments"
        start_line = threading.Barrier(2, timeout=10)

        def book(entrant, *, replay=False):
            token, pet = entrant
            body = {"appointment_type": "wash", "requested_start_at": start.isoformat(),
                    "items": [{"pet_id": pet, "service_item_id": str(shop)}]}
            if not replay:
                start_line.wait()
            return api("createAppointment", "POST", path, token=token, body=body,
                       key=f"k2-first-{shop}-{pet}", want=201)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            pair = list(pool.map(book, entrants))
        expected = len(set(entrants))
        assert len({r["appointment_id"] for r in pair}) == expected
        for entrant, result in zip(entrants, pair):
            assert result["appointment_status"] == "pending" and result == book(entrant, replay=True)
        counts = sql(f"""SELECT
                (SELECT COUNT(*) FROM store_customer WHERE store_id={shop} AND binding_state='bound'),
                (SELECT COUNT(*) FROM store_pet WHERE store_id={shop}),
                (SELECT COUNT(*) FROM appointment WHERE store_id={shop} AND appointment_status='pending'),
                (SELECT COUNT(*) FROM appointment_revision WHERE store_id={shop}),
                (SELECT COUNT(*) FROM appointment_revision_item WHERE store_id={shop}),
                (SELECT COUNT(*) FROM audit_log WHERE store_id={shop} AND action_key='appointment.create'),
                (SELECT COUNT(*) FROM idempotency_record WHERE scope_kind='store' AND scope_id={shop}
                     AND action_key='appointment.create'),
                (SELECT COUNT(*) FROM outbox_event WHERE store_id={shop} AND event_type='appointment.create')""")
        assert list(map(int, counts.split())) == [expected] * 8
    print("PASS first bookings: two customers same slot; duplicate submission one receipt, audit and event", flush=True)


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


def main(scenario=exercise, client_probe='verify_k2_clients.cjs', *, server_control=False, server_env=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java",default="java")
    args=parser.parse_args()
    jar=Path(os.environ.get("NEWPET_TEST_JAR",ROOT/"backend/target/newpet-backend-0.1.0-SNAPSHOT.jar")).resolve()
    if not jar.is_file(): parser.error("Build the backend JAR with Maven Wrapper first.")
    directory=tempfile.TemporaryDirectory(prefix="newpet-k2-")
    with cleanup_scope([("owned fixture directory",directory.cleanup)]):
        folder=directory.name
        work=Path(folder)
        (work/"infra/seed").mkdir(parents=True)
        (work/"scripts").mkdir()
        for name in ("infra/docker-compose.dev.yml","infra/seed/local-test.sql","scripts/seed_local.py"):
            shutil.copy2(ROOT/name,work/name)
        if (server_env or {}).get("SPRING_FLYWAY_TARGET") in ("2","3"):
            shutil.copy2(ROOT/"infra/seed/legacy-v002.sql",work/"infra/seed/local-test.sql")
        mysql,redis,server=port(),port(),port()
        while len({mysql,redis,server})<3: mysql,redis,server=port(),port(),port()
        password=secrets.token_hex(24)
        (work/"infra/.env.dev").write_text(f"NEWPET_DB_PASSWORD={password}\nNEWPET_MYSQL_ROOT_PASSWORD={secrets.token_hex(24)}\n"
                f"NEWPET_MYSQL_PORT={mysql}\nNEWPET_REDIS_PORT={redis}\n",encoding="ascii")
        clean_env={k:v for k,v in os.environ.items() if not k.upper().startswith(("NEWPET_","SPRING_","MYSQL_","REDIS_","SERVER_","MANAGEMENT_","JAVA_TOOL_OPTIONS","JDK_JAVA_OPTIONS","_JAVA_OPTIONS"))}
        env={**clean_env,"COMPOSE_PROJECT_NAME":"newpet-k2-"+secrets.token_hex(6),"NEWPET_AUTH_ENVIRONMENT":"local",
             "SPRING_PROFILES_ACTIVE":"local","NEWPET_MOCK_AUTH_ENABLED":"true","NEWPET_BACKEND_PORT":str(server),
             "NEWPET_REDIS_PORT":str(redis),"NEWPET_DB_PASSWORD":password,"NEWPET_MYSQL_PORT":str(mysql),
             "NEWPET_DB_URL":f"jdbc:mysql://127.0.0.1:{mysql}/newpet_dev?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true"}
        env.pop("NEWPET_MYSQL_ROOT_PASSWORD",None)
        cli=["docker","compose","--env-file","infra/.env.dev","-f","infra/docker-compose.dev.yml"]
        native=None
        if os.environ.get("NEWPET_NATIVE_MYSQL_BIN") or os.environ.get("NEWPET_NATIVE_REDIS_SERVER"):
            from native_fixture import DisposableServices
            native=DisposableServices(work,mysql,redis,password)
        def run(cmd,**kw):
            return subprocess.run(cmd,cwd=work,env=env,check=True,timeout=150,**kw)
        def sql(stmt, *, admin=False):
            if native:
                return native.sql(stmt,admin)
            cmd=cli+["exec","-T","mysql","sh","-c",'export MYSQL_PWD="$MYSQL_PASSWORD"; exec mysql --default-character-set=utf8mb4 -h127.0.0.1 -unewpet_dev -N -B newpet_dev']
            if admin:
                cmd[-1]='export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --default-character-set=utf8mb4 -uroot -N -B newpet_dev'
            result = subprocess.run(cmd,cwd=work,env=env,input=stmt.encode(),capture_output=True,timeout=30)
            if result.returncode:
                raise RuntimeError(result.stderr.decode(errors="replace"))
            return result.stdout.decode().strip()
        def snapshot():
            flags=["--no-tablespaces","--hex-blob","--single-transaction","--skip-lock-tables","--set-gtid-purged=OFF","newpet_dev"]
            if native:
                command=[str(native.client.with_name("mysqldump"+native.ext)),"--no-defaults","-h127.0.0.1",
                         "-P"+str(mysql),"-unewpet_dev",*flags]
                return subprocess.check_output(command,env={**env,"MYSQL_PWD":password},timeout=60)
            return subprocess.check_output(cli+["exec","-T","mysql","sh","-c",
                'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysqldump -uroot "$@"',"dump",*flags],cwd=work,env=env,timeout=60)
        def held_row(table,identifier):
            from fixture_row_lock import held_fixture_row
            return held_fixture_row(sql,table,identifier,native=native,compose=cli,env=env,work=work,mysql_port=mysql,password=password)
        sql.held_row=held_row
        sql.snapshot=snapshot
        sql.native=native
        process=None
        owned_jvm=None
        endpoint=f"http://127.0.0.1:{server}"
        log_path=work/"server.log"
        def stop():
            if process is not None:
                owned_jvm.stop(process)

        def start(*, overrides=None, clock=None):
            """Restart only this JVM. Optional fixed session timestamp is for exact-boundary SQL tests."""
            nonlocal process,owned_jvm
            stop()
            child_env={**env,**(server_env or {}),**(overrides or {})}
            if native:
                child_env.update(SPRING_DATA_REDIS_PASSWORD=native.redis_secret,NEWPET_DB_USER="newpet_dev",NEWPET_REDIS_HOST="127.0.0.1",NEWPET_BIND_ADDRESS="127.0.0.1")
            if clock is not None:
                if not str(clock).replace(".", "", 1).isascii() or not str(clock).replace(".", "", 1).isdecimal():
                    raise ValueError("clock must be UNIX seconds")
                child_env["NEWPET_DB_URL"]+="&sessionVariables=timestamp="+str(clock)
            with log_path.open("wb") as log:
                owned_jvm=OwnedChild.start([args.java,"-jar",str(jar)],cwd=work,env=child_env,stdout=log,stderr=subprocess.STDOUT)
                process=owned_jvm.handle
                for _ in range(100):
                    if process.poll() is not None: break
                    try:
                        with urlopen(endpoint+"/actuator/health/readiness",timeout=2) as r:
                            if json.load(r)["status"]=="UP": return
                    except (URLError,TimeoutError): pass
                    time.sleep(.5)
                # Never copy arbitrary startup logs into CI. C2 must still positively identify
                # the deliberate synthetic-auth guard rejection, not merely a failed start.
                guard = "Synthetic authentication requires the local profile and local auth environment."
                detail = ""
                try:
                    with log_path.open(encoding="utf-8", errors="replace") as startup_log:
                        guard_lines = {"java.lang.IllegalStateException: " + guard,
                                       "Caused by: java.lang.IllegalStateException: " + guard}
                        if any(line.rstrip("\r\n") in guard_lines for line in startup_log):
                            detail = ": " + guard
                except OSError:
                    pass
                raise RuntimeError(f"backend readiness failure (exit={process.poll()}){detail}")

        primary_error=None
        try:
            if native: native.start()
            else: run(cli+["up","-d","--wait"])
            start()
            if native: native.sql((work/"infra/seed/local-test.sql").read_text(encoding="utf-8"),False)
            else: run([sys.executable,"scripts/seed_local.py"])
            if server_control:
                scenario(endpoint+"/api/v1",sql,start)
            else:
                scenario(endpoint+"/api/v1",sql)
            if client_probe is not None:
                run(["node",str(ROOT/"tests"/client_probe),endpoint+"/api/v1"])
        except BaseException as exc:
            primary_error=exc
            if isinstance(exc,Exception) and log_path.exists(): print_dependency_diagnostics(log_path)
            raise
        finally:
            # This fixture owns the Popen handle and its unique native directory or Compose project.
            # A stubborn JVM must never prevent a shutdown attempt for those dependencies.
            cleanup_steps([("JVM",stop),("isolated dependencies",
                           native.stop if native else lambda: run(cli+["down","--volumes"]))],primary_error)


if __name__=="__main__":
    main()
