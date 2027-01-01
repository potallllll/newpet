"""Independent R69 regression: disposable Spring/MySQL/Redis and synthetic WeChat only.

Run with the existing test fixture environment and R69 test JAR:
  python -B tests/verify_r69_invitation_concurrency.py --java /path/to/java
No production access; all accounts, numbers and stores are synthetic local fixtures.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from verify_k2 import main, http_client
from unified_login import exchange, identity


def scenario(base, sql):
    assert base.startswith("http://127.0.0.1:")
    def client():
        return http_client(base, set())

    api = client()
    owner = identity(api, "owner", "staff")

    def registered(person, number):
        limited = exchange(api, person)["access_token"]
        return api("enterCustomerMobile", "POST", "/auth/wechat/enter-phone",
                   token=limited, body={"mobile": number})

    candidates = [registered("join", "19900000004"),
                  registered("join-2", "19900000006")]
    inv = api("createStaffInvitation", "POST", "/owner/staff-invitations",
              **owner, key="qa-r69-invite-001", want=201)
    original = inv["staff_invitation_id"]
    gate = Barrier(2)

    def accept(item):
        p, key = item
        gate.wait(timeout=10)
        # Separate HTTP test clients avoid sharing a mutable trace between threads.
        request = client()
        try:
            return request("acceptStaffInvitation", "POST", "/staff-invitations/accept",
                           token=p["access_token"], key=key,
                           body={"invite_token": inv["invite_token"],
                                 "staff_display_name": "独立测试"})
        except AssertionError as exc:
            assert exc.args[0] == ("acceptStaffInvitation", 409, "STATE_CONFLICT", 200), exc
            return None

    with ThreadPoolExecutor(2) as executor:
        result = list(executor.map(accept, zip(candidates, ["qa-r69-accept-a", "qa-r69-accept-b"])))
    assert sum(x is not None for x in result) == 1
    winning = candidates[next(i for i, x in enumerate(result) if x)]
    losing = candidates[next(i for i, x in enumerate(result) if not x)]
    wid, lid = [x["context"]["platform_user_id"] for x in (winning, losing)]
    assert sql(f"SELECT COUNT(*) FROM active_staff_membership WHERE platform_user_id IN ({wid},{lid})") == "1"
    assert sql(f"SELECT COUNT(*) FROM staff_invitation WHERE staff_invitation_id={original} AND staff_invitation_used_by={wid}") == "1"
    print("PASS two independently registered self-reported WeChats concurrently accept one invite: one successful membership and one consumed invite", flush=True)

    api("registerOwnerStore", "POST", "/owner/store",
        token=winning["access_token"], key="qa-r69-cross-role",
        body={"store_name": "不得新开", "store_address": "Fixture"},
        want=409, error="STATE_CONFLICT")
    api("switchSessionContext", "POST", "/auth/session/switch",
        token=losing["access_token"], body={"target_context": "staff"},
        want=403, error="ACTION_FORBIDDEN")
    print("PASS occupied employee cannot register competing store; race loser cannot enter workbench", flush=True)

    exp = api("createStaffInvitation", "POST", "/owner/staff-invitations",
              **owner, key="qa-r69-expired", want=201)
    expiry_id = exp["staff_invitation_id"]
    # Set an expired fixture while preserving the original schema's exact 12-hour CHECK.
    sql(f"UPDATE staff_invitation SET created_at=UTC_TIMESTAMP(3)-INTERVAL 13 HOUR, "
        f"staff_invitation_expires_at=UTC_TIMESTAMP(3)-INTERVAL 1 HOUR "
        f"WHERE staff_invitation_id={expiry_id}")
    api("previewStaffInvitation", "POST", "/staff-invitations/preview",
        token=losing["access_token"], body={"invite_token": exp["invite_token"]},
        want=409, error="STATE_CONFLICT")
    api("acceptStaffInvitation", "POST", "/staff-invitations/accept",
        token=losing["access_token"], key="qa-r69-expire-accept",
        body={"invite_token": exp["invite_token"], "staff_display_name": "无效"},
        want=409, error="STATE_CONFLICT")
    assert sql(f"SELECT COUNT(*) FROM staff_invitation WHERE staff_invitation_id={expiry_id} AND staff_invitation_used_at IS NULL") == "1"
    assert sql(f"SELECT COUNT(*) FROM active_staff_membership WHERE platform_user_id={lid}") == "0"
    print("PASS expired invite preview and accept both blocked without consuming invite or creating membership", flush=True)


if __name__ == "__main__":
    main(scenario, None)
