"""AUTH-02/07/10: verify both roles of the same synthetic user through real Vue service entry."""
from verify_k2 import main
from verify_m3_1_b import Shop


def same_account(base, sql):
    if not __debug__ or not base.startswith("http://127.0.0.1:") or not base.endswith("/api/v1"):
        raise RuntimeError("only run with the isolated K2 fixture")
    assert sql("SELECT COUNT(*) FROM wechat_binding") == "2"
    assert sql("SELECT COUNT(*) FROM staff") == "1"
    # Pre-provision the second binding only in this empty test DB, not through a real account.
    # Role changes below use the same invite, disable and restore endpoints as the mini-app.
    sql("""INSERT INTO wechat_binding(appid,openid,platform_user_id,bound_at)
        VALUES('YOUR_STAFF_APPID','newpet-m2-join',910001,UTC_TIMESTAMP(3))""")
    t = Shop(base, sql)
    applicant, member = t.staff()

    def customer(active=True):
        row = t.get("getSessionContext", "/auth/session", actor=t.customer)
        assert row["platform_user_id"] == "910001"
        if active:
            assert row["entry_mode"] == "staff"
            assert row["staff_context"] == {
                "staff_id": member, "store_id": "910001", "role_key": "store_staff",
            }
        else:
            assert row["entry_mode"] == "customer" and row["staff_context"] is None
        assert t.get("listOwnedPets", "/customer/pets", actor=t.customer)["items"][0]["pet_id"] == "910001"
        t.get("getStaffWorkbench", "/staff/workbench", actor=t.customer, failure=(403, "APP_AUDIENCE_MISMATCH"))

    def staff(actor):
        row = t.get("getSessionContext", "/auth/session", actor=actor)
        assert row["platform_user_id"] == "910001" and row["staff_context"]["staff_id"] == member
        assert row["staff_context"]["staff_display_name"] == "Fixture join"
        t.get("getStaffWorkbench", "/staff/workbench", actor=actor)
        t.get("listStoreStaff", "/owner/staff", actor=actor, failure=(403, "ACTION_FORBIDDEN"))
        t.get("listOwnedPets", "/customer/pets", actor=actor, failure=(403, "APP_AUDIENCE_MISMATCH"))
        return row["staff_context"]

    customer()
    ctx = staff(applicant)
    route = "/owner/staff/" + member
    disabled = t.write("disableStaff", route + "/disable", "disable-dual", {"row_version": ctx["row_version"]})
    customer(False)
    t.get("getStaffWorkbench", "/staff/workbench", actor=applicant, failure=(401, "SESSION_REVOKED"))
    no_role = t.login("staff", "join")
    assert t.get("getSessionContext", "/auth/session", actor=no_role)["staff_context"] is None
    restored = t.write("restoreStaff", route + "/restore", "restore-dual", {"row_version": disabled["row_version"]})
    assert restored["staff_status"] == "active"
    t.get("getStaffWorkbench", "/staff/workbench", actor=applicant, failure=(401, "SESSION_REVOKED"))
    customer()
    staff(t.login("staff", "join"))
    assert sql("SELECT COUNT(*) FROM wechat_binding WHERE platform_user_id=910001") == "2"
    print("PASS same customer with active staff hint: audiences remain separate through disable and restore")


if __name__ == "__main__":
    main(same_account, "verify_k3_clients.cjs")
