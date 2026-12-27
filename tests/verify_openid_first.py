"""OpenID-first acceptance. Starts only owned disposable services; no external URL/real WeChat option.

Uses the existing explicitly local WeChat provider. Everything after that boundary is the
actual application, authorization checks, database transactions, and HTTP contract.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import base64
from decimal import Decimal
from hashlib import sha256
import secrets
from verify_k2 import http_client, main
from verify_single_appid import FACTS, VERS
from unified_login import exchange

RESTRICTED = {"state": "wechat_authenticated", "phone_bound": False}
DENIED = {"want": 403, "error": "PHONE_BINDING_REQUIRED"}
GONE = {"want": 401, "error": "SESSION_REVOKED"}
INVALID = {"want": 401, "error": "INVALID_AUTH_PROOF"}


def verify_upgrade(base, sql, start):
    assert sql(VERS) == "001,002,003,004"
    # A five-minute legacy challenge is not a session and cannot survive this cutover.
    sql("""INSERT INTO auth_wechat_challenge(challenge_token_digest,appid,session_epoch,challenge_kind,seal_key_ref,sealed_context,issued_at,expires_at)
    VALUES(UNHEX(REPEAT('31',32)),'YOUR_UNIFIED_APPID',UNHEX(REPEAT('11',16)),'phone','v1',REPEAT('x',32),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)+INTERVAL 5 MINUTE)""")
    sql("""INSERT INTO wallet_account(wallet_account_id,store_id,customer_id,principal_balance,bonus_balance)
    VALUES(8001,910001,910001,27.15,2.30);
    INSERT INTO wallet_ledger(store_id,wallet_account_id,event_kind,fact_id,principal_before,bonus_before,principal_delta,bonus_delta,occurred_at,created_at)
    VALUES(910001,8001,'recharge',87,0,0,27.15,2.30,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3));
    INSERT INTO consumption_order(order_id,store_id,customer_id,order_type,order_status,source_channel,occurred_at,created_at)
    VALUES(88001,910001,910001,'product','open','fixture',UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))""")
    before = sql(FACTS)
    checks = "SELECT CONCAT_WS(':',version,checksum) FROM flyway_schema_history WHERE success AND installed_rank<=4 ORDER BY installed_rank"
    old = sql(checks)
    snapshot = sql.snapshot().decode("utf8")
    start(overrides={"SPRING_FLYWAY_TARGET": "5"})
    assert sql(VERS) == "001,002,003,004,005"
    assert sql(FACTS) == before and sql(checks) == old
    assert sql("SELECT COUNT(*) FROM auth_wechat_challenge WHERE consumed_at IS NULL AND sealed_context IS NOT NULL") == "0"
    assert sql("SELECT COUNT(*) FROM auth_wechat_session") == "0"
    sql("CREATE DATABASE openid_v004_restore; USE openid_v004_restore;\n"+snapshot, admin=True)
    assert sql("USE openid_v004_restore;"+VERS, admin=True) == "001,002,003,004"
    assert sql("USE openid_v004_restore;"+FACTS, admin=True) == before
    print("PASS populated V004 -> V005: original checksums/bindings/users' business facts unchanged; prior backup restored separately", flush=True)


def api_helpers(base):
    api = http_client(base, set())

    def limited(name):
        answer = exchange(api, name)
        assert answer["state"] == "wechat_authenticated" and answer["context"] == RESTRICTED
        return answer["access_token"]

    def ctx(token, **opts):
        return api("getSessionContext", "GET", "/auth/session", token=token, **opts)

    def phone(token, code, **opts):
        return api("verifyWeChatPhone", "POST", "/auth/wechat/phone", token=token,
                   body={"wx_phone_code": "local-"+code+"-phone"}, **opts)

    def rebind(token, **opts):
        return api("confirmWeChatRebind", "POST", "/auth/wechat/rebind", token=token,
                   body={"confirmed": True}, key="openid-confirm-rebind", **opts)
    return api, limited, ctx, phone, rebind


def verify_login(base, sql):
    api, limited, ctx, phone, rebind = api_helpers(base)
    counts = "SELECT (SELECT COUNT(*) FROM platform_user),(SELECT COUNT(*) FROM wechat_binding),(SELECT COUNT(*) FROM store_customer),(SELECT COUNT(*) FROM active_staff_membership),(SELECT COUNT(*) FROM auth_miniapp_session)"
    before = sql(counts)
    first, second = limited("new"), limited("new")
    assert first != second and ctx(first) == ctx(second) == RESTRICTED
    assert api("listPublicStores", "GET", "/stores", token=first)["items"]
    for operation, method, path, kwargs in (
        ("switchSessionContext","POST","/auth/session/switch",{"body":{"target_context":"staff"}}),
        ("listOwnedPets","GET","/customer/pets",{}),
        ("listOwnMessages","GET","/messages",{}),
        ("getOwnWallet","GET","/customer/stores/910001/wallet",{}),
        ("createAppointment","POST","/customer/stores/910001/appointments",{"body":{}, "key":"openid-test-book"}),
        ("previewStaffInvitation","POST","/staff-invitations/preview",{"body":{"invite_token":"a"*43}}),
        ("registerOwnerStore","POST","/owner/store",{"body":{"store_name":"Fixture","store_address":"Fixture"}, "key":"openid-test-owner"}),
        ("getStaffWorkbench","GET","/staff/workbench",{}),
    ):
        api(operation, method, path, token=first, **kwargs, **DENIED)
    phone(first, "no-such-code", **INVALID)
    assert ctx(first) == RESTRICTED and sql(counts) == before
    ctx(second, audience="staff", want=403, error="APP_AUDIENCE_MISMATCH")
    print("PASS restricted-only recovery, public content, no Platform User/Customer/membership, denied private business, failed phone proof does not log out", flush=True)
    # Parallel attempts for the same identity can only upgrade once; revocation is not just a UI flag.
    gate = Barrier(2, timeout=10)
    def attempt(token):
        gate.wait()
        try:
            return phone(token, "new")
        except AssertionError as exc:
            assert exc.args[0] == ("verifyWeChatPhone", 401, "SESSION_REVOKED", 200), exc
            return None
    with ThreadPoolExecutor(2) as pool: results = list(pool.map(attempt, (first, second)))
    assert sum(r is not None for r in results) == 1
    full = next(r for r in results if r)
    assert full["state"] == "authenticated"
    pid = full["context"]["platform_user_id"]
    assert pid not in ("910001", "910002") and full["context"]["staff_context"] is None
    assert ctx(full["access_token"]) == full["context"]
    for token in (first, second):
        ctx(token, **GONE)
        phone(token, "new", **GONE)
    assert exchange(api, "new")["context"] == full["context"]
    assert sql("SELECT COUNT(*) FROM store_customer WHERE platform_user_id="+pid) == "0"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.bind' AND object_id="+pid) == "1"
    sql("UPDATE platform_user SET account_status='disabled' WHERE platform_user_id="+pid)
    api("exchangeWeChat","POST","/auth/wechat/exchange",body={"wx_login_code":"local-new"},want=403,error="ACTION_FORBIDDEN")
    ctx(full["access_token"], **GONE)
    print("PASS exactly one atomic parallel promotion, sibling session revocation, no automatic store linkage, new verified login, disabled account rejected", flush=True)


def verify_rebind(base, sql):
    api, limited, ctx, phone, rebind = api_helpers(base)
    original = exchange(api, "customer")["access_token"]
    l1, l2 = limited("conflict"), limited("conflict")
    r1 = phone(l1, "conflict")["challenge_token"]
    ctx(r1, **GONE)
    assert ctx(original)["platform_user_id"] == "910001"
    assert ctx(l1) == RESTRICTED
    api("logoutSession", "DELETE", "/auth/session", token=l1, want=204)
    rebind(r1, **INVALID)
    ctx(l1, **GONE)
    assert ctx(l2) == RESTRICTED
    def cancel(l, r, **opts):
        return api("cancelWeChatRebind", "POST", "/auth/wechat/rebind/cancel", token=l, body={"challenge_token":r}, **opts)
    already = phone(l2, "conflict")["challenge_token"]
    cancel(l1, already, **GONE)  # wrong, logged-out session cannot act
    cancel(l2, already, want=204)
    cancel(l2, already, want=204)
    rebind(already, **INVALID)
    assert ctx(l2) == RESTRICTED and ctx(original)["platform_user_id"] == "910001"
    r2 = phone(l2, "conflict")["challenge_token"]
    phone(l2, "no-such-code", **INVALID)  # a new attempted number invalidates the previous confirmation
    rebind(r2, **INVALID)
    assert ctx(l2) == RESTRICTED and ctx(original)["platform_user_id"] == "910001"
    final = phone(l2, "conflict")["challenge_token"]
    cancel(l2, already, want=204)  # delayed repeat must not cancel the newer confirmation
    assert ctx(original)["platform_user_id"] == "910001"
    # A separate active restricted session cannot be restored as a privileged credential afterwards.
    l3 = limited("conflict")
    cancel(l3, final, want=204)  # cannot cancel another session's pending confirmation
    full = rebind(final)
    assert full["state"] == "authenticated" and ctx(full["access_token"])["platform_user_id"] == "910001"
    for token in (l2, l3, original): ctx(token, **GONE)
    rebind(final, **INVALID)
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.rebind'") == "1"
    print("PASS explicit same-AppID rebind, idempotent exact cancellation, logout/new attempt invalidates old confirmation, old full/limited tokens revoked and original platform identity retained", flush=True)


def verify_expiry(base, sql, start):
    api, limited, ctx, phone, rebind = api_helpers(base)
    # Fresh random test-only key/epoch, constant for two JVMs; no external config.
    keys = {name:base64.b64encode(secrets.token_bytes(size)).decode()
            for name,size in (("NEWPET_AUTH_KEY",32),("NEWPET_SESSION_EPOCH",16))}
    start(overrides=keys)
    l = limited("conflict")
    r = phone(l, "conflict")["challenge_token"]
    start(overrides=keys)
    assert ctx(l) == RESTRICTED
    sql("UPDATE auth_wechat_app SET enabled=FALSE WHERE appid='YOUR_UNIFIED_APPID'")
    ctx(l, **GONE)
    rebind(r, **INVALID)
    sql("UPDATE auth_wechat_app SET enabled=TRUE WHERE appid='YOUR_UNIFIED_APPID'")
    # Move only this isolated fixture row's idle/issued/hard window; don't wait or alter a system clock.
    sql("UPDATE auth_wechat_session SET issued_at=issued_at-INTERVAL 3 HOUR,hard_expires_at=hard_expires_at-INTERVAL 3 HOUR,idle_expires_at=UTC_TIMESTAMP(3)-INTERVAL 1 SECOND")
    ctx(l, **GONE)
    rebind(r, **INVALID)
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='auth.rebind'") == "0"
    fresh = limited("conflict")
    current = phone(fresh, "conflict")["challenge_token"]
    keys["NEWPET_SESSION_EPOCH"] = base64.b64encode(secrets.token_bytes(16)).decode()
    start(overrides=keys)
    ctx(fresh, **GONE)
    rebind(current, **INVALID)
    # Check renewal right up to the absolute boundary using only this fixture's
    # connection-local database clock. Do not alter the real system clock or any live deployment.
    last = limited("conflict")
    digest = sha256(last.encode()).hexdigest()
    predicate = " WHERE token_digest=UNHEX('"+digest+"')"
    row = " FROM auth_wechat_session" + predicate
    hard = Decimal(sql("SELECT UNIX_TIMESTAMP(hard_expires_at)"+row))
    sql("UPDATE auth_wechat_session SET idle_expires_at=hard_expires_at-INTERVAL 1 MINUTE"+predicate)
    start(overrides=keys, clock=hard-Decimal(100))
    assert ctx(last) == RESTRICTED
    assert Decimal(sql("SELECT UNIX_TIMESTAMP(idle_expires_at)"+row)) == hard
    final = phone(last, "conflict")["challenge_token"]
    assert Decimal(sql("SELECT UNIX_TIMESTAMP(rebind_expires_at)"+row)) == hard
    start(overrides=keys, clock=hard)
    ctx(last, **GONE)
    rebind(final, **INVALID)
    print("PASS restart restoration, disabled issuer, idle and epoch expiry; idle renewal and confirmation capped at the 12h boundary and both invalid exactly at cutoff", flush=True)


if __name__ == "__main__":
    main(verify_upgrade, None, server_control=True, server_env={"SPRING_FLYWAY_TARGET":"4"})
    for suite in (verify_login, verify_rebind):
        main(suite, None)
    main(verify_expiry, None, server_control=True)
