"""The existing disposable Compose harness; never run this against an existing MySQL/Redis server."""
from verify_k2 import main

TABLE="settlement_receivable_fact"
HISTORY="SELECT GROUP_CONCAT(version ORDER BY installed_rank) FROM flyway_schema_history WHERE version IS NOT NULL"
COUNTS="SELECT (SELECT COUNT(*) FROM staff),(SELECT COUNT(*) FROM store_customer),(SELECT COUNT(*) FROM platform_user)"
ABSENT=f"SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE table_schema=DATABASE() AND table_name='{TABLE}'"


def upgraded(base,sql,start):
    assert sql(HISTORY)=="001,002"
    assert sql(ABSENT)=="0"
    before=sql(COUNTS)
    start(overrides={"SPRING_FLYWAY_TARGET":"3"})
    assert sql(HISTORY)=="001,002,003"
    assert sql(COUNTS)==before
    assert sql(f"SELECT COUNT(*) FROM {TABLE}")=="0"
    print("PASS isolated MySQL V002 populated upgrade: only V003 applied, seeded originals unchanged, no auto-filled evidence.")


def fresh(base,sql):
    assert sql(HISTORY)=="001,002,003,004,005,006,007"
    assert sql(f"SELECT COUNT(*) FROM {TABLE}")=="0"
    print("PASS isolated MySQL fresh V001+V002+V003+V004+V005, empty new evidence table.")


if __name__ == "__main__":
    main(upgraded,None,server_control=True,server_env={"SPRING_FLYWAY_TARGET":"2"})
    main(fresh,None)
