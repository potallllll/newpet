"""BRD-06: act in both Vue clients, verify one private rejection and no boarding/settlement."""
import json
import subprocess

from verify_k2 import ROOT, main


def boarding_decline(base, sql):
    if not __debug__ or not base.startswith("http://127.0.0.1:") or not base.endswith("/api/v1"):
        raise RuntimeError("only run with the isolated K2 test fixture")
    assert sql("SELECT COUNT(*) FROM appointment") == "0"
    subprocess.run(
        ["node", str(ROOT / "tests" / "verify_boarding_decline.cjs"), base],
        cwd=ROOT, check=True, timeout=120,
    )
    assert sql("SELECT appointment_status FROM appointment") == "cancelled"
    assert sql("SELECT COUNT(*) FROM audit_log WHERE action_key='appointment.staff_cancel'") == "1"
    evidence = """SELECT a.new_state FROM audit_log a
        JOIN appointment b ON b.store_id=a.store_id AND b.appointment_id=a.object_id
        WHERE a.action_key='appointment.declined_boarding' AND a.object_type='appointment'"""
    assert sql(f"SELECT COUNT(*) FROM ({evidence}) t") == "1"
    pet = sql("SELECT store_pet_id FROM store_pet WHERE owner_pet_id=910001 AND store_id=910001")
    assert pet.isdecimal()
    assert json.loads(sql(evidence)) == {pet: {
        "boarding_admission_check_status": "unable_to_check",
        "boarding_admission_decision": "declined",
        "boarding_admission_notes": "BRD06-private",
    }}
    for table in ("consumption_order", "boarding_stay", "order_settlement", "payment_record"):
        assert sql(f"SELECT COUNT(*) FROM {table}") == "0", table
    print("BRD-06: one cancellation, one checked pet, one audit fact, no boarding/order/bill/payment.")


if __name__ == "__main__":
    main(boarding_decline, None)
