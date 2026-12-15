"""Self-contained synthetic test fixtures. No real receipts or production actions."""
import csv
import json
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parents[1] / "scripts/local_delivery_review/m6_m7"
TOOL = HERE / "review_intake.py"
M = runpy.run_path(str(TOOL))


def end_record(end, history=("uploaded", "submitted", "approved"), batch="B0001"):
    row = json.loads((HERE / (end + ".json")).read_text(encoding="utf-8"))
    key = f"SIM.{batch}.{end}"
    row.update(batch=batch, pair_ref=f"SIM.{batch}.shared.pair", status=history[-1],
               refs={k: f"{key}.{k}" for k in row["refs"]},
               events=[{"state": s, "ref": f"{key}.{n:02}.{s}"}
                       for n, s in enumerate(history, 1)])
    return row


def sample():
    days, facts = [], []
    for i in range(1, 8):
        d = f"2001-01-0{i}"
        days.append([f"D{i}", "S0001", d, "simulated", "R0001", "enough", "0", "no", "no", "", ""])
        for source in ("ledger", "newpet"):
            # Two split lines are independent facts. The second one is logged the following day.
            for j, (kind, channel, value) in enumerate((
                ("appointment", "none", 1), ("completion", "none", 1),
                ("receipt", "cash", 8000), ("receipt", "offline", 2000),
                ("refund", "cash", 200), ("stock", "none", -1), ("balance", "none", -100),
                ("receipt", "cash", 3000),
            )):
                late = source == "newpet" and j == 3
                registered = f"2001-01-0{i+1}T00:02:00+08:00" if late else f"{d}T23:40:00+08:00"
                facts.append([source, "S0001", f"O{i:03}{2 if j == 7 else 1}", f"B{i:04}",
                              f"E{i:03}{j}", kind, channel, "X0001",
                              f"{d}T23:{j:02}:00+08:00", registered, str(value)])
    return days, facts


def table(base, name, header, rows):
    with (base / name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def cli(base, *args):
    out = subprocess.run([sys.executable, "-I", "-B", str(base / TOOL.name), *args],
                         capture_output=True, text=True, timeout=10)
    if out.stderr or out.returncode not in (0, 1, 2):
        raise RuntimeError("CLI failed unexpectedly")
    return json.loads(out.stdout), out.returncode


class Review(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="np-m6-sim-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        shutil.copyfile(TOOL, self.path / TOOL.name)
        self.customer = end_record("customer")
        self.staff = end_record("staff")
        self.days, self.facts = sample()

    def save(self):
        for name in M["ENDS"]:
            (self.path / (name + ".json")).write_text(json.dumps(getattr(self, name)), encoding="utf-8")
        table(self.path, "pilot-days.csv", M["DAYS"], self.days)
        table(self.path, "pilot-facts.csv", M["FACTS"], self.facts)

    def run_case(self, code, label=None):
        self.save()
        if code == 1:
            with self.assertRaises(ValueError):
                M["inspect"](self.path)
            return
        out, actual = M["inspect"](self.path)
        self.assertEqual(actual, code)
        if label:
            self.assertEqual(out["pilot_check"], label)
        return out

    def test_01_blank(self):
        self.assertEqual(cli(HERE, "--templates")[1], 0)
        out, code = cli(HERE)
        self.assertEqual(code, 2)
        self.assertNotIn("input_error", out)
        self.assertFalse(out["simulated_pair_complete"])
        self.assertFalse(out["suite_coverage_complete"])
        self.assertFalse(out["simulation_exercise_complete"])
        self.assertEqual(out["simulated_status"], {"customer": "not_run", "staff": "not_run"})

    def test_02_pair_abstract_only(self):
        self.save()
        out, code = cli(self.path)
        self.assertEqual((code, out["days_with_facts"], out["source_rows"]), (0, 7, 112))
        self.assertTrue(out["daily_totals_equal"])
        self.assertTrue(out["suite_coverage_complete"])
        self.assertTrue(out["simulation_exercise_complete"])
        counts = out["coverage_by_category"]
        self.assertEqual(sum(c["matched_rows"] for c in counts.values()), 56)
        self.assertEqual(counts["receipt"],
                         dict(matched_rows=21, matched_days=7, ledger_rows=21, newpet_rows=21))
        for k in ("submission_authorized", "release_authorized", "release_ready",
                  "official_review_verified", "real_pilot_days"):
            self.assertIn(k, out)
            self.assertFalse(out[k])
        self.assertEqual(cli(self.path, "--templates")[1], 1)

    def test_03_audience_swap(self):
        self.customer, self.staff = self.staff, self.customer
        self.run_case(1)

    def test_04_wrong_artifact_ref(self):
        self.staff["refs"]["build"] = self.customer["refs"]["build"]
        self.run_case(1)

    def test_05_pair_mismatch(self):
        self.staff = end_record("staff", batch="B0002")
        self.run_case(1)

    def test_06_required_fields(self):
        for k in M["FIELDS"]:
            with self.subTest(k=k):
                self.staff = end_record("staff")
                del self.staff["refs"][k]
                self.run_case(1)

    def test_07_cannot_skip_submission(self):
        self.staff = end_record("staff", ("approved",))
        self.run_case(1)

    def test_08_one_side_rejected(self):
        self.staff = end_record("staff", ("uploaded", "submitted", "rejected"))
        self.assertFalse(self.run_case(2)["simulated_pair_complete"])

    def test_09_recorded_supplement(self):
        self.staff = end_record("staff", ("uploaded", "submitted", "needs_more", "supplemented", "approved"))
        self.run_case(0, "simulation_matched")

    def test_10_cross_side_event(self):
        self.staff["events"][-1] = self.customer["events"][-1]
        self.run_case(1)

    def test_11_wrong_commit(self):
        self.customer["source"] = "a" * 40
        self.run_case(1)

    def test_12_must_reject_drift(self):
        self.staff["unwanted"] = "UNTRUSTED_MARKER"
        self.save()
        out, code = cli(self.path)
        self.assertEqual(code, 1)
        self.assertNotIn("UNTRUSTED_MARKER", json.dumps(out))
        self.assertFalse(out["release_ready"])

    def test_13_duplicate_key(self):
        self.save()
        path = self.path / "staff.json"
        data = path.read_text(encoding="utf-8")
        path.write_text('{"status":"not_run",' + data[1:], encoding="utf-8")
        self.assertEqual(cli(self.path)[1], 1)

    def test_14_consecutive_days(self):
        self.days[2][2] = "2001-01-06"
        self.run_case(1)

    def test_15_insufficient_sample(self):
        self.days[0][5] = "insufficient"
        self.run_case(2, "hold")

    def test_16_unexplained(self):
        self.days[0][6], self.days[0][9] = "1", "I0001"
        self.run_case(2, "hold")

    def test_17_stop_event(self):
        for flag in ("access", "wrong", "duplicate", "loss", "unusable"):
            self.days[1][7], self.days[1][9] = flag, "I0001"
            self.run_case(2, "hold")

    def test_18_equal_total_wrong_orders(self):
        self.facts[10][-1], self.facts[15][-1] = "7900", "3100"
        self.assertTrue(self.run_case(2, "mismatch")["daily_totals_equal"])

    def test_19_time_and_channel(self):
        self.facts[10][6] = "offline"
        self.assertFalse(self.run_case(2, "mismatch")["daily_totals_equal"])

    def test_20_invalid_registration(self):
        self.facts[10][9] = "2001-01-01T01:00:00+08:00"
        self.run_case(1)

    def test_21_duplicate_split(self):
        self.facts.append(self.facts[-1])
        self.run_case(1)

    def test_22_missing_fact(self):
        self.facts.pop()
        self.run_case(2, "mismatch")

    def test_23_missing_day(self):
        self.facts = self.facts[:-16]
        self.run_case(2, "hold")

    def test_24_mismatched_store(self):
        self.facts[15][1] = "S0010"
        self.run_case(1)

    def test_25_no_decimal_mistakes(self):
        self.facts[2][-1] = "80.00"
        self.run_case(1)

    def test_26_separate_evidence(self):
        self.customer = json.loads((HERE / "customer.json").read_text(encoding="utf-8"))
        self.assertFalse(self.run_case(2)["simulated_pair_complete"])

    def test_27_no_missing_end(self):
        self.save()
        (self.path / "staff.json").unlink()
        out, code = cli(self.path)
        self.assertEqual(code, 1)
        self.assertFalse(out["release_ready"])

    def test_28_only_appointments(self):
        self.facts = [f for f in self.facts if f[5] == "appointment"]
        self.save()
        out, code = cli(self.path)
        self.assertEqual(code, 2)
        self.assertEqual(out["pilot_check"], "simulation_matched")
        self.assertTrue(out["daily_totals_equal"])
        self.assertFalse(out["suite_coverage_complete"])
        self.assertFalse(out["simulation_exercise_complete"])
        counts = out["coverage_by_category"]
        self.assertEqual(counts["appointment"]["matched_days"], 7)
        self.assertEqual(counts["refund"]["matched_rows"], 0)

    def test_29_six_kinds_but_one_missing_day(self):
        self.facts = [f for f in self.facts if not (f[5] == "stock" and f[3] == "B0007")]
        out = self.run_case(2, "simulation_matched")
        self.assertFalse(out["suite_coverage_complete"])
        self.assertEqual(out["coverage_by_category"]["stock"]["matched_days"], 6)

    def test_30_unpaired_events_do_not_count(self):
        self.facts[13][-1] = "-2"
        self.facts = [f for f in self.facts if not (f[5] == "balance" and f[0] == "newpet")]
        out = self.run_case(2, "mismatch")
        self.assertFalse(out["suite_coverage_complete"])
        counts = out["coverage_by_category"]
        self.assertEqual(counts["stock"]["matched_days"], 6)
        self.assertEqual(counts["balance"],
                         dict(matched_rows=0, matched_days=0, ledger_rows=7, newpet_rows=0))

    def test_31_do_not_collapse_channel_names(self):
        self.facts[3][6], self.facts[11][6] = "wechat", "alipay"
        out = self.run_case(2, "mismatch")
        self.assertFalse(out["daily_totals_equal"])
        self.assertFalse(out["simulation_exercise_complete"])
        self.assertEqual(out["coverage_by_category"]["receipt"]["matched_rows"], 20)

    def test_32_coverage_does_not_clear_incidents(self):
        self.days[0][7], self.days[0][9:11] = "wrong", ["I0001", "F0001"]
        out = self.run_case(2, "hold")
        self.assertTrue(out["suite_coverage_complete"])
        self.assertFalse(out["simulation_exercise_complete"])

    def test_33_cli_invalid_arguments_are_static(self):
        expected = dict(input_error="invalid_cli_arguments", mode="simulation_only",
                        suite_coverage_complete=False, simulation_exercise_complete=False,
                        real_pilot_days=0, official_review_verified=False,
                        release_ready=False, submission_authorized=False, release_authorized=False)
        # No fixture files in this temp directory: reject arguments before reading input files.
        for args in (("preview-note",), ("--preview-note",), ("--tem",), ("--templates=preview",)):
            with self.subTest(args=args):
                self.assertEqual(cli(self.path, *args), (expected, 2))

    def test_34_cli_help_works(self):
        for option in ("--help", "-h"):
            with self.subTest(option=option):
                out = subprocess.run([sys.executable, "-I", "-B", str(self.path / TOOL.name), option],
                                     capture_output=True, text=True, timeout=10)
                self.assertEqual(out.returncode, 0)
                self.assertEqual(out.stderr, "")
                self.assertIn("review_intake.py", out.stdout)
                self.assertIn("--templates", out.stdout)

    def test_35_regular_input_stat_is_portable(self):
        check_input = M["regular_input"]
        regular = dict(st_mode=stat.S_IFREG, st_size=8)
        # Synthetic stat metadata. No junctions, links or extra filesystem access.
        self.assertTrue(check_input(SimpleNamespace(**regular)))
        self.assertTrue(check_input(SimpleNamespace(**regular, st_file_attributes=0)))
        self.assertFalse(check_input(SimpleNamespace(**regular,
                         st_file_attributes=M["WINDOWS_REPARSE_POINT"])))
        self.assertFalse(check_input(SimpleNamespace(st_mode=stat.S_IFDIR, st_size=8)))

    def test_36_marks_fixture_offline_rows(self):
        self.save()
        out, code = cli(self.path)
        self.assertEqual((code, out["pilot_check"]), (0, "simulation_matched"))
        self.assertEqual(out["channel_classification_counts"], {"SIMULATED_CHANNEL": 14})
        self.assertFalse(out["release_ready"])
        self.assertEqual(out["real_pilot_days"], 0)
        blank, code = cli(HERE, "--templates")
        self.assertEqual(code, 0)
        self.assertEqual(blank["channel_classification_counts"], {"SIMULATED_CHANNEL": 0})

    def test_37_actual_channel_names_remain_distinct_fixture_labels(self):
        for f in self.facts:
            if f[6] == "offline":
                f[6] = "wechat"
        self.save()
        out, code = cli(self.path)
        self.assertEqual((code, out["pilot_check"]), (0, "simulation_matched"))
        self.assertEqual(out["channel_classification_counts"], {"SIMULATED_CHANNEL": 0})
        self.assertTrue(out["daily_totals_equal"])
        self.assertTrue(out["simulation_exercise_complete"])
        self.assertFalse(out["release_ready"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
