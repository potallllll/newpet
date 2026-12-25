"""Disposable native-client transport regression; not a production diagnostic."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import secrets
from native_fixture import DisposableServices, MysqlFixtureError
from verify_k2 import port


def main():
    with TemporaryDirectory(prefix="newpet-local-transport-") as tmp:
        fixture = DisposableServices(Path(tmp), port(), port(), secrets.token_hex(32))
        try:
            fixture.start()
            sql = fixture.sql
            sql("CREATE TABLE transport_receipts(n INT PRIMARY KEY, label VARCHAR(16)) CHARACTER SET utf8mb4")
            # The fixture owns exactly one new database and one Redis. Every *write*
            # is submitted once. A successful blank SELECT must not be 'corrected' by
            # retrying it; an actually empty query result remains valid.
            def check(n):
                assert sql(f"SELECT {n}") == str(n), f"missing scalar {n}"
                assert sql(f"INSERT INTO transport_receipts VALUES({n},'实测'); SELECT label FROM transport_receipts WHERE n={n}") == "实测", n
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(check, range(1, 401)))
            assert sql("SELECT COUNT(*), SUM(n) FROM transport_receipts") == "400\t80200"
            assert sql("SELECT n FROM transport_receipts WHERE n = 0") == ""
            try:
                sql("INSERT INTO transport_receipts VALUES(1,'duplicate')")
            except MysqlFixtureError:
                pass
            else:
                raise AssertionError("duplicate key error was lost")
            assert sql("SELECT COUNT(*) FROM transport_receipts") == "400"
        finally:
            fixture.stop()
    print("PASS native SQL transport: 400 concurrent scalars, 400 exactly-once UTF-8 writes with readback, empty result and database error preserved.")


if __name__ == "__main__":
    main()
