"""Only synthetic log records; no service, database, or HTTP client."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "archive_app02_attempts.py"
sys.path.insert(0, str(CLI.parent))
from archive_app02_attempts import EvidenceError, correlate, parse_classification, parse_event

FIRST = "f0308161-a100-4000-8000-000000000001"
SECOND = "f0308161-a100-4000-8000-000000000002"
UNRELATED = "f0308161-a100-4000-8000-000000000003"
OPERATION = "2509f9ea-2200-4000-8000-000000000004"
OTHER_OP = "2509f9ea-2200-4000-8000-000000000005"
TIME = "2026-01-01T00:00:00Z"


def response(request_id=FIRST, status=503, **optional):
    return json.dumps({"kind": "response", "request_id": request_id, "http_status": status, **optional})


def transaction(request_id=FIRST, outcome="committed", **optional):
    return json.dumps({"kind": "transaction", "request_id": request_id, "outcome": outcome, **optional})


def classification(request_id=FIRST, kind="CannotAcquireLockException", state="40001", code="1213"):
    return (f"Dependency unavailable: request_id={request_id}, status=503, "
            f"exception_type={kind}, sql_state={state}, vendor_code={code}")


def combine(events=(), log=()):
    return correlate([*(parse_classification(line) for line in log),
                      *(parse_event(line) for line in events)])


class CorrelationTests(unittest.TestCase):
    def test_same_request_joins_three_independent_records(self):
        row, = combine([transaction(outcome="rolled_back", at_utc=TIME), response(at_utc=TIME)],
                       [classification(FIRST.upper())])["attempts"]
        self.assertEqual(row["http_status"], 503)
        self.assertEqual(row["response_at_utc"], TIME)
        self.assertEqual(row["dependency"],
                         {"exception_type": "CannotAcquireLockException", "sql_state": "40001", "vendor_code": 1213})
        self.assertEqual(row["transaction_outcome"], "rolled_back")
        self.assertEqual(row["transaction_at_utc"], TIME)
        self.assertFalse(row["notes"])

    def test_attempts_stay_separate_with_explicit_operation_link(self):
        first, second = combine([response(operation_ref=OPERATION),
                                 response(SECOND, 201, operation_ref=OPERATION), transaction(SECOND)],
                                [classification()])["attempts"]
        self.assertNotEqual(first["attempt"], second["attempt"])
        self.assertTrue(first["operation"] and first["operation"] == second["operation"])
        self.assertEqual([first["http_status"], second["http_status"]], [503, 201])
        self.assertIsNone(second["dependency"])
        self.assertEqual(first["transaction_outcome"], "unknown")
        self.assertEqual(second["transaction_outcome"], "committed")

    def test_no_inferred_operation_link_from_matching_times(self):
        rows = combine([response(at_utc=TIME), response(SECOND, 201, at_utc=TIME)])["attempts"]
        self.assertEqual([row["operation"] for row in rows], [None, None])

    def test_missing_ids_are_unlinked_not_guessed(self):
        result = combine([response(at_utc=TIME), transaction(None, at_utc=TIME), response(None, 201)],
                         [classification("none")])
        row, = result["attempts"]
        self.assertIsNone(row["dependency"])
        self.assertEqual(row["transaction_outcome"], "unknown")
        self.assertEqual(result["unlinked_records"], {"response": 1, "dependency": 1, "transaction": 1})

    def test_unrelated_evidence_not_borrowed(self):
        missing_response, observed = combine([response(at_utc=TIME), transaction(UNRELATED, at_utc=TIME)],
                                             [classification(UNRELATED)])["attempts"]
        self.assertEqual([(r["http_status"], r["transaction_outcome"]) for r in (missing_response, observed)],
                         [(None, "committed"), (503, "unknown")])
        self.assertIsNotNone(missing_response["dependency"])
        self.assertIsNone(observed["dependency"])

    def test_explicit_commit_can_coexist_with_failure_status(self):
        row, = combine([response(), transaction()], [classification()])["attempts"]
        self.assertEqual(row["transaction_outcome"], "committed")
        self.assertEqual(row["http_status"], 503)

    def test_http_201_and_503_do_not_infer_a_transaction(self):
        first, second = combine([response(), response(SECOND, 201)], [classification()])["attempts"]
        self.assertEqual([r["transaction_outcome"] for r in (first, second)], ["unknown", "unknown"])

    def test_duplicate_records_do_not_conflict(self):
        row, = combine([response(at_utc=TIME), response(at_utc="2026-01-01T00:00:00.0Z"),
                        transaction(), transaction()], [classification()] * 2)["attempts"]
        self.assertFalse(row["notes"])
        self.assertEqual(row["transaction_outcome"], "committed")

    def test_conflicting_response_withholds_cross_source_association(self):
        row, = combine([response(), response(status=201), transaction()], [classification()])["attempts"]
        self.assertIsNone(row["http_status"])
        self.assertIsNone(row["dependency"])
        self.assertEqual(row["transaction_outcome"], "unknown")
        self.assertIn("response_identity_conflict", row["notes"])

    def test_conflicting_operation_refs_do_not_join_any_attempt(self):
        row, = combine([response(operation_ref=OPERATION), response(operation_ref=OTHER_OP),
                        transaction()])["attempts"]
        self.assertIsNone(row["operation"])
        self.assertEqual(row["transaction_outcome"], "unknown")

    def test_response_time_conflict_quarantines_the_id(self):
        row, = combine([response(at_utc=TIME), response(at_utc="2026-01-01T00:00:01Z"), transaction()],
                       [classification()])["attempts"]
        self.assertIsNone(row["response_at_utc"])
        self.assertIsNone(row["http_status"])
        self.assertIn("response_identity_conflict", row["notes"])

    def test_conflicting_classifications_stay_unknown(self):
        row, = combine([response()], [classification(), classification(kind="Fault", state="none", code="none")])[
            "attempts"]
        self.assertIsNone(row["dependency"])
        self.assertIn("dependency_conflict", row["notes"])

    def test_503_classification_does_not_overwrite_a_recorded_non503_response(self):
        row, = combine([response(status=201), transaction()], [classification()])["attempts"]
        self.assertEqual(row["http_status"], 201)
        self.assertIsNone(row["dependency"])
        self.assertIn("dependency_response_conflict", row["notes"])
        self.assertEqual(row["transaction_outcome"], "committed")

    def test_transaction_conflict_is_unknown(self):
        row, = combine([response(), transaction(), transaction(outcome="rolled_back")])["attempts"]
        self.assertEqual(row["transaction_outcome"], "unknown")
        self.assertIsNone(row["transaction_at_utc"])
        self.assertIn("transaction_conflict", row["notes"])

    def test_transaction_timestamp_conflict_is_unknown(self):
        row, = combine([transaction(at_utc=TIME), transaction(at_utc="2026-01-01T00:00:01Z")])["attempts"]
        self.assertEqual(row["transaction_outcome"], "unknown")
        self.assertIn("transaction_conflict", row["notes"])

    def test_explicit_unknown_is_not_a_counterclaim_to_terminal_evidence(self):
        row, = combine([transaction(outcome="unknown"), transaction(outcome="rolled_back")])["attempts"]
        self.assertEqual(row["transaction_outcome"], "rolled_back")

    def test_no_free_form_class_output(self):
        row, = combine([response()], [classification(kind="UnlistedSyntheticClass")])["attempts"]
        self.assertIsNone(row["dependency"])
        self.assertIn("dependency_unknown", row["notes"])
        self.assertNotIn("UnlistedSyntheticClass", json.dumps(row))

    def test_fault_without_sql_metadata(self):
        row, = combine([response()], [classification(kind="Fault", state="none", code="none")])["attempts"]
        self.assertEqual(row["dependency"], {"exception_type": "Fault", "sql_state": None, "vendor_code": None})


class ValidationTests(unittest.TestCase):
    def test_wrong_id_bad_clock_bool_status_and_extra_fields_rejected(self):
        for line in (response("not-an-id"), response(at_utc="2026-02-30T12:00:00Z"),
                     response(status=True), response(status=103), response(raw_data="illustration"),
                     transaction(outcome="maybe")):
            with self.subTest(line=line), self.assertRaises(EvidenceError):
                parse_event(line)

    def test_invalid_json_duplicate_field_aggregate_and_nan_rejected(self):
        for line in ('{"kind":"response","kind":"transaction"}', '{"appointments_aggregate": {}}',
                     '{"kind":"response","http_status":NaN}'):
            with self.subTest(line=line), self.assertRaises(EvidenceError):
                parse_event(line)

    def test_refuses_raw_log_prefix_or_suffix_and_invalid_vendor_code(self):
        for line in ("raw-prefix " + classification(), classification() + " arbitrarily-extra",
                     classification(code="2147483648")):
            with self.subTest(line=line), self.assertRaises(EvidenceError):
                parse_classification(line)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)], cwd=ROOT,
                              capture_output=True, encoding="utf-8", check=False, timeout=15)

    def test_cli_report_aliases_are_new_and_no_source_ids_or_paths_escape(self):
        with tempfile.TemporaryDirectory() as temp:
            events, log = Path(temp) / "events.ndjson", Path(temp) / "diagnostics.txt"
            events.write_bytes((response(operation_ref=OPERATION) + "\r\n" + transaction(outcome="rolled_back")
                                + "\r\n" + response(SECOND, 201, operation_ref=OPERATION)).encode("utf-8-sig"))
            log.write_text(classification() + "\n", encoding="utf-8")
            outputs = [self.run_cli("--source", "synthetic", "--events", events, "--classifications", log)
                       for _ in range(2)]
        for result in outputs:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")
            for sensitive in (FIRST, SECOND, OPERATION, "events.ndjson", "diagnostics.txt"):
                self.assertNotIn(sensitive, result.stdout)
        first, second = [json.loads(result.stdout)["attempts"] for result in outputs]
        self.assertEqual([row["http_status"] for row in first], [503, 201])
        self.assertEqual(first[0]["transaction_outcome"], "rolled_back")
        self.assertEqual(first[0]["operation"], first[1]["operation"])
        self.assertNotEqual(first[0]["attempt"], second[0]["attempt"])
        self.assertNotEqual(first[0]["operation"], second[0]["operation"])

    def test_cli_missing_id_has_counter_without_synthetic_join(self):
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "unlinked.log"
            log.write_text(classification("none"), encoding="utf-8")
            result = self.run_cli("--source", "sanitized", "--classifications", log)
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report["attempts"], [])
        self.assertEqual(report["unlinked_records"]["dependency"], 1)

    def test_cli_refuses_atomic_export_on_invalid_data_and_does_not_echo(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "synthetic-private-marker.jsonl"
            file.write_text(response() + "\n" + response(memo="synthetic-private-marker"), encoding="utf-8")
            result = self.run_cli("--source", "synthetic", "--events", file)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("events line 2", result.stderr)
        self.assertNotIn("synthetic-private-marker", result.stderr)

    def test_cli_requires_source_declaration_and_at_least_one_file(self):
        for args in (("--events", "synthetic-private-marker.jsonl"),
                     ("--source", "raw"), ("--source", "sanitized")):
            result = self.run_cli(*args)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("synthetic-private-marker", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_cli_refuses_oversize_invalid_utf8_and_long_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "synthetic.ndjson"
            for payload in (b" " * (2 * 1024 * 1024 + 1), b"\xff", b" " * 4097):
                with self.subTest(size=len(payload)):
                    file.write_bytes(payload)
                    result = self.run_cli("--source", "synthetic", "--events", file)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
