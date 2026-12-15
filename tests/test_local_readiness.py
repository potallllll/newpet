"""Check report logic against fabricated summaries; no processes other than the CLI."""
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/local_delivery_review/local_readiness.py"
spec = spec_from_file_location("local_readiness", SCRIPT)
m = module_from_spec(spec)
spec.loader.exec_module(m)
BLOCKED = (
    "full_local_acceptance", "app02_fixed_verified", "docker_original_verified",
    "c2_all_boundaries_verified", "wechat_device_verified", "target_verified",
    "deployment_authorized", "release_ready", "services_started_by_report",
)


def cli(*args, cwd=None):
    return subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPT), *args],
                          stdin=subprocess.DEVNULL, capture_output=True, cwd=cwd, timeout=12, encoding="utf-8")


class SnapshotTests(unittest.TestCase):
    def assert_safe(self, report):
        for k in BLOCKED:
            self.assertIs(report[k], False, k)
        self.assertEqual({x["state"] for x in report["limits"]}, {"NOT_RUN", "MANUAL", "TARGET_ONLY"})
        self.assertEqual(len(report["limits"]), 8)
        self.assertIn("APP-02", json.dumps(report["limits"], ensure_ascii=False))

    def assert_rejected(self, report):
        self.assert_safe(report)
        self.assertEqual(report["local_core"], "UNVERIFIED")
        self.assertEqual(report["checks"], [])
        self.assertEqual(report["receipts_checked"], 0)
        self.assertNotIn("PASS", m.render(report))


class StandaloneTests(SnapshotTests):
    """No historical files needed. A fabricated report must never produce a CLI pass."""
    def test_expected_commit_required(self):
        with patch.object(m.approved, "load_manifest", side_effect=AssertionError("unexpected read")):
            for ref in ("", "75f051d", "19eff06", "0" * 40):
                with self.subTest(ref=ref):
                    self.assert_rejected(m.project(None, ref, None, None))

    def test_bad_input_does_not_leak(self):
        with patch.object(m.approved, "load_manifest", side_effect=OSError("SYNTHETIC_PATH")):
            r = m.project(None, m.REVISION, None, None)
        self.assert_rejected(r)
        self.assertNotIn("SYNTHETIC_PATH", json.dumps(r) + m.render(r))

    def test_cli_missing_manifest_is_not_inferred_from_directory(self):
        result = cli("--root", str(SCRIPT.parent), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)
        self.assert_rejected(report)
        self.assertEqual(report["error"]["code"], "manifest_required")

    def test_cli_stale_expected_revision(self):
        result = cli("--expect-revision", "f" * 40, "--json")
        self.assertEqual(result.returncode, 2)
        report = json.loads(result.stdout)
        self.assert_rejected(report)
        self.assertEqual(report["error"]["code"], "EXPECTED_REVISION_MISMATCH")

    def test_nonlocal_roots_rejected_before_loading(self):
        roots = [Path("..") / "missing"]
        if sys.platform == "win32":
            roots.extend([Path("Z:relative"), Path(r"\\invalid.invalid\share\newpet")])
        with patch.object(Path, "lstat", side_effect=AssertionError("unexpected stat")):
            for root in roots:
                with self.subTest(root=root):
                    self.assert_rejected(m.project(root, m.REVISION, SCRIPT, "a" * 64))

    def test_cli_malformed_options_have_fixed_plain_diagnostic(self):
        tag = "SAMPLE_ARGUMENT_42"
        tests = [
            ("--" + tag,), ("--json", tag), ("--json=" + tag,),
            ("--roo", tag), ("--expect-rev", tag), ("--expect-revision",),
            ("--root",), ("--manifest",), ("--expect-manifest-sha256",),
            ("--manifest", tag, "--manifest", tag),
            ("--expect-manifest-sha256", tag, "--expect-manifest-sha256", tag),
            ("--expect-revision="), ("--json", "--json"),
            ("--root", str(SCRIPT), "--root=" + str(SCRIPT)),
            ("--expect-revision", m.REVISION, "--expect-revision=" + tag),
            ("--help", "--json"), ("-hh",), ("--help", "--" + tag),
        ]
        for options in tests:
            with self.subTest(options=options):
                result = cli(*options)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertEqual(result.stderr, "参数错误。运行 --help 查看用法。\n")

    def test_cli_help_alone(self):
        for option in ("--help", "-h"):
            with self.subTest(option=option):
                result = cli(option)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stderr, "")
                self.assertIn("local_readiness.py", result.stdout)
                self.assertIn("--expect-revision", result.stdout)


def make_fake_receipts(files, jar, day, marker):
    common = {"revision": m.REVISION, "source_zip_sha256": files["source"]["sha256"],
              "server_zip_sha256": files["server"]["sha256"], "server_jar_sha256": jar}
    b = dict(common, date_Asia_Shanghai=day, tracked_diff=False,
             byte_identical_checkout_files=408, byte_identical_test_files=88,
             package_server_test_verify={"release_ready": False, "service_started": False,
                                         "environment_shape": "not_checked"})
    records = []
    for n in range(34):
        suite = "k4" if n == 0 else ("c1_cache" if n == 32 else ("c1_lock" if n == 33 else f"case-{n}"))
        mode = "retained-fk" if n == 0 else ("C1-native" if n >= 32 else "fixture")
        records.append({"pass": True, "suite": suite, "runner_revision": mode,
                        "vue": [f"entry-{n}"] if n < 15 else [], "ready": True,
                        "postcheck_external_channel_rows": 0,
                        "clean": {"listeners_remaining": 0, "scratch_absent": True}})
    records.append({"pass": False, "suite": "k4", "runner_revision": "initial"})
    b.update(cases=records, counts={"attempts": 35, "assertion_retries": 1, "inline_cleanup_receipts": 34,
                                  "passed_native_additions": 2, "passed_original_scenarios": 32,
                                  "original_vue_entrypoints_included": 15, "after_all_tmp_dbs": 0,
                                  "after_all_owned_processes": 0})
    ok_gate = dict(passed=True, external_channel_delivery_rows=0,
                   cleanup={"listeners_remaining": 0, "temporary_scenario_directory_removed": True})
    valid_cfg = dict(spring_profile="local", status=503, code="DEPENDENCY_UNAVAILABLE",
                     healthy_dependencies=True, snapshot_unchanged=True)
    g = dict(common, started_utc_plus_08=day + "T10:00:00+08:00",
             finished_utc_plus_08=day + "T10:01:00+08:00", track_diff=False,
             checked_source_files=408, scratch_removed=True, raw_logs_persisted=False,
             scenarios={"c1_input_gate_native": dict(ok_gate, native_lock_checks=[
                 {"rows_held": n, "elapsed_seconds": 1.0, "limit_seconds": 9.5} for n in (4, 5)]),
                        "c2_closed_config_local": dict(ok_gate, configurations=[
                            dict(valid_cfg, case=k) for k in
                            ("switch-default-absent", "switch-false", "fixture-login-off",
                             "fixture-login-off-and-auth-mode-not-local")],
                             control=dict(status=201, new_posted_amount="3.00", paid_amount="13.00",
                                          supplements=1, audit_entries=1, idempotency_receipts=1,
                                          same_key_same_receipt=True, original_initial_payments_preserved=True))})
    pair = files["mini_index"]["sha256"]
    e = dict(result="PASS", source=m.REVISION, pair_sha256=pair, profile="synthetic", actual_WeChat=False,
             real_network=False, release_ready=False, files=123, count=8, simulated_requests=77,
             cases=[dict(role="customer" if n < 3 else "staff", scenario=f"script-{n}",
                         requests=10 if n < 7 else 7) for n in range(8)])
    note = "合成测试，不是历史回执。\n" + m.REVISION + " " + pair + "\n"
    note += marker + "\n"
    return b, g, e, note


class FixtureTests(SnapshotTests):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="newpet-readiness-fixture-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base / "data"
        self.root.mkdir()
        self.manifest = base / "approved-fixture.json"
        self.jar, self.day = "a" * 64, "2001-01-01"
        labels = set(m.approved.INVENTORY_KEYS + m.approved.RECEIPT_KEYS)
        files = {k: self.row(k, k.encode()) for k in labels}
        self.marker = "118 项：仅合成测试，无历史业务数据。"
        self.b, self.g, self.e, self.note = make_fake_receipts(files, self.jar, self.day, self.marker)
        for label, value in zip(m.approved.RECEIPT_KEYS, (self.b, self.g, self.e, self.note)):
            raw = (value if isinstance(value, str) else json.dumps(value)).encode()
            files[label] = self.row(label, raw)
            self.root.joinpath(files[label]["path"]).write_bytes(raw)
        obj = dict(schema=m.approved.SCHEMA, revision=m.REVISION, snapshot_date=self.day,
                   server_jar_sha256=self.jar, page_summary_marker=self.marker, files=files)
        raw = json.dumps(obj).encode()
        self.manifest.write_bytes(raw)
        self.expected = sha256(raw).hexdigest()
        self.pins = {key: (row["path"], row["bytes"], row["sha256"]) for key, row in files.items()}
        self.pair = self.pins["mini_index"][2]
        self.args = ("--root", str(self.root), "--manifest", str(self.manifest),
                     "--expect-manifest-sha256", self.expected)

    @staticmethod
    def row(key, raw):
        return dict(path=f"{key}.synthetic", bytes=len(raw), sha256=sha256(raw).hexdigest())

    def test_cli_json(self):
        result = cli(*self.args, "--json", "--expect-revision", m.REVISION)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        r = json.loads(result.stdout)
        self.assert_safe(r)
        self.assertEqual((r["revision"], r["local_core"]), (m.REVISION, "PASS"))
        self.assertEqual(r["receipts_checked"], 4)
        self.assertNotIn(str(self.root), result.stdout)
        self.assertNotIn(self.expected, result.stdout)
        b, g, e, n = [x["counts"] for x in r["checks"]]
        self.assertEqual(b, {"attempts": 35, "original": 32, "windows_additions": 2,
                             "passed": 34, "harness_failed_before_retry": 1, "vue_included": 15})
        self.assertEqual(g, {"supplemental_groups": 2, "c2_closed_configs": 4,
                             "c2_posted_once": "3.00", "c2_total": "13.00"})
        self.assertEqual(e, {"entry_groups": 8, "simulated_requests": 77})
        self.assertEqual(n, {"page_checks_markdown_only": 118})

    def test_cli_text(self):
        result = cli(*self.args)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertNotIn(str(self.root), result.stdout)
        self.assertNotIn(self.expected, result.stdout)
        for phrase in ("34 个场景", "已含 15", "首次 K4", "C1", "4/4", "文字回执", "重启后",
                       "NOT_RUN", "MANUAL", "TARGET_ONLY", "APP-02", "禁止据此部署或发布"):
            self.assertIn(phrase, result.stdout)

    def test_each_drift_or_missing_aborts_projection(self):
        for name, key in m.RECEIPT_KEYS.items():
            path = self.root / self.pins[key][0]
            saved = path.read_bytes()
            for missing in (True, False):
                with self.subTest(receipt=name, missing=missing):
                    if missing:
                        path.unlink()
                    else:
                        path.write_bytes(saved + b"\n")
                    try:
                        result = cli(*self.args, "--json")
                        self.assertEqual(result.returncode, 2)
                        r = json.loads(result.stdout)
                        self.assert_rejected(r)
                        self.assertEqual(r["error"]["item"], name)
                    finally:
                        path.write_bytes(saved)

    def test_replacement_manifest_never_self_approves(self):
        self.manifest.write_bytes(self.manifest.read_bytes() + b" ")
        result = cli(*self.args, "--json")
        self.assertEqual(result.returncode, 2)
        r = json.loads(result.stdout)
        self.assert_rejected(r)
        self.assertEqual(r["error"]["code"], "manifest_digest")

    def test_baseline_must_match_across_receipts(self):
        for key in ("revision", "server_jar_sha256", "source_zip_sha256", "server_zip_sha256",
                    "finished_utc_plus_08"):
            with self.subTest(key=key), self.assertRaises(m.Rejected):
                m.validate_base(self.b, {**self.g, key: "stale"}, self.pins, self.jar, self.day)

    def test_failed_attempt_and_included_vue_must_not_be_inflated(self):
        for key in ("attempts", "passed_original_scenarios", "passed_native_additions",
                    "assertion_retries", "original_vue_entrypoints_included", "after_all_tmp_dbs"):
            b = deepcopy(self.b)
            b["counts"][key] += 1
            with self.subTest(key=key), self.assertRaises(m.Rejected):
                m.validate_backend(b)
        b = deepcopy(self.b)
        next(r for r in b["cases"] if not r["pass"])["pass"] = True
        with self.assertRaises(m.Rejected):
            m.validate_backend(b)

    def test_backend_postconditions(self):
        b = deepcopy(self.b)
        b["cases"][0]["postcheck_external_channel_rows"] = 1
        with self.assertRaises(m.Rejected):
            m.validate_backend(b)
        b = deepcopy(self.b)
        b["cases"][0]["clean"]["listeners_remaining"] = 1
        with self.assertRaises(m.Rejected):
            m.validate_backend(b)

    def test_c1_held_rows_and_elapsed_bound(self):
        for change in ({"rows_held": 5}, {"elapsed_seconds": 9.5}):
            g = deepcopy(self.g)
            g["scenarios"]["c1_input_gate_native"]["native_lock_checks"][0].update(change)
            with self.subTest(change=change), self.assertRaises(m.Rejected):
                m.validate_gates(g)

    def test_c2_health_and_no_write_mandatory(self):
        for change in ({"snapshot_unchanged": False}, {"healthy_dependencies": False},
                       {"status": 200}, {"spring_profile": "wrong"}, {"case": "switch-false"}):
            g = deepcopy(self.g)
            g["scenarios"]["c2_closed_config_local"]["configurations"][0].update(change)
            with self.subTest(change=change), self.assertRaises(m.Rejected):
                m.validate_gates(g)

    def test_c2_positive_control_posted_once(self):
        for change in ({"supplements": 2}, {"audit_entries": 0}, {"same_key_same_receipt": False},
                       {"paid_amount": "16.00"}, {"original_initial_payments_preserved": False}):
            g = deepcopy(self.g)
            g["scenarios"]["c2_closed_config_local"]["control"].update(change)
            with self.subTest(change=change), self.assertRaises(m.Rejected):
                m.validate_gates(g)

    def test_synthetic_client_cannot_claim_production_or_duplicate_cases(self):
        for change in ({"source": "stale"}, {"pair_sha256": "stale"}, {"real_network": True},
                       {"release_ready": True}, {"actual_WeChat": True}, {"profile": "target"},
                       {"simulated_requests": 76}, {"count": 7}):
            with self.subTest(change=change), self.assertRaises(m.Rejected):
                m.validate_client({**self.e, **change}, self.note, self.pair, self.marker)
        e = deepcopy(self.e)
        e["cases"][0]["scenario"] = e["cases"][1]["scenario"]
        with self.assertRaises(m.Rejected):
            m.validate_client(e, self.note, self.pair, self.marker)

    def test_page_count_requires_separate_receipt(self):
        with self.assertRaises(m.Rejected):
            m.validate_client(self.e, self.note.replace("118 项", "119 项"), self.pair, self.marker)


if __name__ == "__main__":
    m.configure_output()
    unittest.main(verbosity=2)
