"""Exercise the A2 auditor through its CLI. Everything is an invented envelope, never an HTTP/DB run."""
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory


CLI = Path(__file__).resolve().parents[1] / "scripts" / "a2_target_sample_audit.py"
ROLES = ("staff_self", "owner_store", "owner_staff")
DAYS = (1, 7, 31)
MONEY = ("consumption_paid", "consumption_refunded", "net_consumption", "recharge_paid")
OH = ("role", "days", *MONEY)
SH = ("slot", "run_sha256", "request_ref", "actor_role", "operation", "staff_filter", "date_from",
      "date_to", "clock_ref", "start_us", "end_us", "http", "cache_control", *MONEY,
      "app_boot_ref", "db_boot_ref", "first_authenticated_report")


def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()


def encode(header, rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, header, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def run(*args):
    return subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)], capture_output=True,
                          text=True, timeout=20, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


class CaptureAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        root = Path(cls.tmp.name)
        cls.man, cls.ora, cls.dat = [root / name for name in ("run.json", "oracle.csv", "samples.csv")]
        oracle = []
        cls.money = {}
        for i, role in enumerate(ROLES, 1):
            for days in DAYS:
                # One scope has a negative net; recharges are independent from consumption.
                paid, refund = i*days, 4
                m = dict(zip(MONEY, [f"{x}.00" for x in (paid, refund, paid-refund, i)]))
                cls.money[role, days] = m
                oracle.append(dict(role=role, days=days, **m))
        cls.oraw = encode(OH, oracle)
        cls.meta = dict(format="newpet.a2.tranche1", app_commit="1"*40, date_to="2026-01-10",
                        source_mapping_sha256=digest("synthetic source"), fixture_sha256=digest("synthetic seed"),
                        targets={v: dict(version=v+".13", profile_sha256=digest("profile"+v),
                                         clock_ref=digest("clock"+v)) for v in ("8.0","8.4")},
                        oracle_sha256=digest(cls.oraw))
        cls.mraw = json.dumps(cls.meta, sort_keys=True).encode()
        cls.context = digest(cls.mraw)
        cls.rows, cls.idx = [], {}
        for v in ("8.0","8.4"):
            tick = 0
            for primary_role in ROLES:
                for days in DAYS:
                    for stage, count in (("solo",100), ("dual",100), ("cold",5)):
                        for rnd in range(1,count+1):
                            tick += 10_000_000
                            legs = [("primary",primary_role)]
                            if stage == "dual":
                                legs.append(("companion", "owner_store" if primary_role=="staff_self" else "staff_self"))
                            for lane, role in legs:
                                slot = f"{v}/{primary_role}/{days}/{stage}/{rnd:03}/{lane}"
                                start = tick + (100 if lane == "companion" else 0)
                                duration = 2_000_000 if days == 1 else 3_000_000
                                if stage == "cold" and not (v=="8.4" and role=="staff_self" and days==1):
                                    duration += 500_000  # other cold observations are reported, not a new SLA
                                cls.idx[slot] = len(cls.rows)
                                cls.rows.append(dict(slot=slot, run_sha256=cls.context, request_ref=digest("request"+slot),
                                    actor_role="store_staff" if role=="staff_self" else "merchant_owner",
                                    operation="getOwnPerformance" if role=="staff_self" else "getStorePerformance",
                                    staff_filter="fixture_staff" if role=="owner_staff" else "none",
                                    date_from=str(date(2026,1,10)-timedelta(days=days-1)), date_to="2026-01-10",
                                    clock_ref=digest("clock"+v), start_us=str(start), end_us=str(start+duration),
                                    http="200", cache_control="no-store", **cls.money[role,days],
                                    app_boot_ref=digest("app"+slot) if stage=="cold" else "",
                                    db_boot_ref=digest("db"+slot) if stage=="cold" else "",
                                    first_authenticated_report="1" if stage=="cold" else ""))

    def audit(self, changes=None, *, omit=(), extra=(), meta=None, oracle=None):
        rows = list(self.rows)
        for slot, changeset in (changes or {}).items():
            idx = self.idx[slot]
            rows[idx] = {**rows[idx], **changeset}
        keep = (r for r in rows if r["slot"] not in omit)
        self.man.write_bytes(self.mraw if meta is None else meta)
        self.ora.write_bytes(self.oraw if oracle is None else oracle)
        self.dat.write_bytes(encode(SH, [*keep, *extra]))
        return run("audit", self.man, self.ora, self.dat)

    def reject(self, proc, phrase):
        self.assertEqual(proc.returncode, 1, proc.stdout[:160])
        self.assertEqual(proc.stdout, "")
        self.assertIn(phrase, proc.stderr)

    def test_01_plan_independently_enumerated(self):
        p = run("plan"); self.assertEqual(p.returncode, 0)
        rows = list(csv.DictReader(io.StringIO(p.stdout)))
        self.assertEqual({r["slot"] for r in rows}, set(self.idx))
        self.assertEqual(len(rows), 5490)
        self.assertEqual(Counter((r["stage"],r["lane"]) for r in rows), {
            ("solo","primary"):1800, ("dual","primary"):1800, ("dual","companion"):1800, ("cold","primary"):90})
        self.assertEqual(run("header","samples").stdout.strip(), ",".join(SH))
        self.assertEqual(run("header","oracle").stdout.strip(), ",".join(OH))

    def test_02_complete_false_release(self):
        p=self.audit(); self.assertEqual(p.returncode, 0, p.stderr)
        r=json.loads(p.stdout)
        self.assertEqual(r["status"],"CAPTURE_CONSISTENT_ONLY"); self.assertFalse(r["release_authorized"])
        self.assertEqual((len(r["warm_cells"]),r["warm_primary"],r["companions"],len(r["cold_individual_us"])),
                         (36,3600,1800,90))
        self.assertTrue(all(c["n"]==100 and c["p95_us"]==c["budget_us"] for c in r["warm_cells"]))
        self.assertEqual(r["samples_sha256"], digest(self.dat.read_bytes()))

    def test_03_slot_request_completeness(self):
        key="8.0/staff_self/1/solo/001/primary"
        with self.subTest("missing"):
            self.reject(self.audit(omit=(key,)), "missing 1 planned")
        with self.subTest("duplicate"):
            self.reject(self.audit(extra=(self.rows[0],)), "unknown/duplicate slot")
        with self.subTest("unknown secret suppressed"):
            p=self.audit({key:{"slot":"do-not-echo-this"}});self.reject(p,"unknown/duplicate slot")
            self.assertNotIn("do-not-echo-this",p.stderr)
        with self.subTest("replayed response"):
            self.reject(self.audit({key:{"request_ref": self.rows[1]["request_ref"]}}),"invalid/reused request")

    def test_04_scope_dates_http_money(self):
        key="8.4/owner_staff/7/dual/001/primary"
        for change, msg in (({"actor_role":"store_staff"},"fixture actor"),({"staff_filter":"none"},"route/scope"),
            ({"operation":"getOwnPerformance"},"route/scope"),({"date_from":"2026-01-05"},"date range"),
            ({"http":"503"},"HTTP/cache"),({"cache_control":"public"},"HTTP/cache"),
            ({"consumption_paid":"21.0"},"invalid amount"),({"consumption_refunded":"9.00"},"accounting identity"),
            ({"recharge_paid":"0.00"},"ledger mismatch"),({"end_us":"NaN"},"timer interval"),
            ({"run_sha256":"0"*64},"unexpected run manifest")):
            with self.subTest(change=change):
                self.reject(self.audit({key:change}),msg)

    def test_05_concurrency_and_solo(self):
        peer="8.0/owner_store/31/dual/005/companion"; a=self.rows[self.idx[peer]-1]
        with self.subTest("touching is not overlap"):
            self.reject(self.audit({peer:{"start_us":a["end_us"],"end_us":str(int(a["end_us"])+100)}}),"no positive overlap")
        with self.subTest("incomparable clocks"):
            self.reject(self.audit({peer:{"clock_ref":digest("different")}}),"clock domain")
        with self.subTest("solo not alone"):
            self.reject(self.audit({self.rows[1]["slot"]:{"start_us":self.rows[0]["start_us"]}}),"unplanned overlap")
        with self.subTest("missing companion"):
            self.reject(self.audit(omit=(peer,)),"missing 1 planned")

    def test_06_nearest_rank_and_bounds(self):
        for days in (1,7,31):
            changes={}
            for i in range(1,7):
                key=f"8.0/staff_self/{days}/solo/{i:03}/primary"
                changes[key]={"end_us":str(int(self.rows[self.idx[key]]["end_us"])+1)}
                if i==5:
                    # Exactly five slow out of 100 leave the nearest-rank p95 at the inclusive boundary.
                    p=self.audit(changes); self.assertEqual(p.returncode,0,p.stderr)
            self.reject(self.audit(changes),"warm p95 exceeded")

    def test_07_cold_is_separate(self):
        key="8.4/staff_self/1/cold/001/primary"
        row=self.rows[self.idx[key]]; other=self.rows[self.idx[key]+1]
        for change, msg in (({"end_us":str(int(row["end_us"])+1)},"individual cold budget"),
            ({"app_boot_ref":other["app_boot_ref"]},"independent cold restart"),
            ({"db_boot_ref":other["db_boot_ref"]},"independent cold restart"),
            ({"first_authenticated_report":"2"},"independent cold restart")):
            with self.subTest(change=change):
                self.reject(self.audit({key:change}),msg)
        self.reject(self.audit({self.rows[0]["slot"]:{"first_authenticated_report":"1"}}),"warm/cold mixed")

    def test_08_independent_inputs(self):
        self.reject(self.audit(oracle=self.oraw+b"\n"), "independent oracle digest")
        ng=json.loads(self.mraw); ng["targets"]["8.4"]["version"]="8.0.46"
        self.reject(self.audit(meta=json.dumps(ng).encode()),"exact engine")
        truncated=self.oraw.splitlines(keepends=True)[:-1]
        ng=json.loads(self.mraw); ng["oracle_sha256"]=digest(b"".join(truncated))
        self.reject(self.audit(meta=json.dumps(ng).encode(),oracle=b"".join(truncated)),"missing independent oracle")
        self.reject(self.audit(meta=self.mraw[:-1]+b',"app_commit":"duplicate"}'),"duplicate manifest key")


    def test_09_current_project_contract(self):
        root = CLI.parents[1]
        spec = json.loads((root / "contracts/openapi.batch-a.json").read_text(encoding="utf-8"))
        cmp = spec["components"]
        for path, name, params in (
                ("/staff/performance/me", "getOwnPerformance", {"date_from", "date_to"}),
                ("/owner/performance", "getStorePerformance", {"date_from", "date_to", "staff_id"})):
            op = spec["paths"][path]["get"]
            self.assertEqual(op["operationId"], name)
            self.assertEqual({cmp["parameters"][k["$ref"].split("/")[-1]]["name"]
                              for k in op["parameters"]}, params)
            response = op["responses"]["200"]
            self.assertEqual(response["headers"]["Cache-Control"], {"$ref": "#/components/headers/NoStore"})
            self.assertEqual(response["content"]["application/json"]["schema"]["properties"]["data"],
                             {"$ref": "#/components/schemas/Performance"})
        self.assertEqual(cmp["headers"]["NoStore"]["schema"]["const"], "no-store")
        self.assertEqual(set(cmp["schemas"]["Performance"]["required"]), set(MONEY))


if __name__ == "__main__":
    unittest.main(verbosity=2)
