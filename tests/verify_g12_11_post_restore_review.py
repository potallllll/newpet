"""G12-11 fixed-baseline *document* review. No HTTP, DB, shell or service calls."""
import argparse
import copy
import csv
import hashlib
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = "docs/execution/v10-g12-11-post-restore-authorization.md"
SPEC = "contracts/openapi.batch-a.json"
MATRIX = "contracts/authorization-matrix.csv"
JAVA = "backend/src/main/java/com/newpet/"
PINS = {
    SPEC: "0bb2d568a555ef983027ec791a8a8e8a798428293d9d4b546fd9105f03f3e2ea",
    MATRIX: "395d5b7840d9cdecf068500546fab8a8a7a0eecf092665ca7b106265a0d77e63",
    # APP-02 write-only delta reviewed against the original read paths; see DOC.
    JAVA + "web/K2Controller.java": "974b80f7615122c5f4525c9ad12fcf117111e44b0b93c6da03c6a48099741a56",
    JAVA + "auth/Sessions.java": "498d5213a59d1cce00da97a3a5fa1c702356ffcce849b96012eeee67702b474c",
    JAVA + "auth/Secrets.java": "e5a612a304057720ae5e11025d3a444f2eed6418a9797e3da45824708c88daa2",
    JAVA + "order/OrderViews.java": "fde2ccd6512d320647ed8de0ab7469df94db1ba198aac682634f7dfc8e707d71",
    JAVA + "service/ServiceRecords.java": "23709f8d8b7a89498c979bb25002964e518e48d65f59d069c1a00b783a846e79",
}
CANDIDATES = {
    "getOwnOrder": ("/customer/stores/{store_id}/orders/{order_id}", "customer"),
    "getStaffOrder": ("/staff/orders/{order_id}", "staff"),
}
# The earlier private batch was inspected, not re-executed. The expected record
# fixes its provenance and prevents accidental promotion/combination of evidence.
EXPECTED = {
    "model_reference": "1ee56b6d5e3799e70ea52681f805a5bdda68ad02",
    "source_baseline": "25c6ba35e4e41ef6c26ec279ce7323c258f2bdce",
    "historical_model": dict(cases=11, assertions_positive=90, assertions_reject_or_boundary=70,
                             synthetic_signatures=312, verifier_accept_controls=3,
                             verifier_reject_controls=75, pending=1, unknown=1),
    "read_design_candidates": sorted(CANDIDATES),
    "main_detail_auth": "ordinary_renewal_possible",
    "downstream": dict.fromkeys(("D1", "D2", "D3", "D4"), "not_run"),
    "real_measurements_seconds": dict.fromkeys(("mysql_rpo", "mysql_rto", "objects_rpo", "objects_rto")),
    "formal_g12": {"accepted": 0, "total": 12},
    "resolution": {"read_permit": False, "integration_authorized": False, "release": "HOLD"},
}
START = "<!-- G12-11-SCOPE:BEGIN -->\n```json\n"
END = "\n```\n<!-- G12-11-SCOPE:END -->"
METHODS = {"get", "post", "put", "delete", "patch", "head", "options", "trace"}


class ReviewMismatch(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise ReviewMismatch(code)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate_key")
        result[key] = value
    return result


def register(text):
    require(text.count(START) == 1 and text.count(END) == 1, "scope_fence")
    before, _, rest = text.partition(START)
    require(END not in before and END in rest, "scope_fence")
    return json.loads(rest.partition(END)[0], object_pairs_hook=unique)


def check_register(record):
    require(isinstance(record, dict) and record.keys() == EXPECTED.keys(), "scope_keys")
    for key, value in EXPECTED.items():
        # JSON type equality: a numeric zero is NOT false and is NOT a missing metric.
        require(json.dumps(record[key], sort_keys=True) == json.dumps(value, sort_keys=True),
                "scope:" + key)


def check_pins(raw):
    for name, digest in PINS.items():
        require(hashlib.sha256(raw[name]).hexdigest() == digest, "source_drift:" + name)


def check_surface(spec, rows):
    operations = {}
    entries = {}
    for path, item in spec["paths"].items():
        for method, op in item.items():
            if method in METHODS:
                key = op["operationId"]
                require(key not in operations, "duplicate_operation")
                operations[key] = (method.upper(), path, op)
    for row in rows:
        key = row["operation_id"]
        require(key not in entries, "duplicate_matrix_operation")
        entries[key] = row
    shape = {k: (m, p) for k, (m, p, _) in operations.items()}
    require(shape == {k: (r["method"], r["path"]) for k, r in entries.items()}, "surface_mismatch")
    get_count = sum(method == "GET" for method, _ in shape.values())
    require(len(shape) == 147 and get_count == 54, "surface_size")
    for key, (path, audience) in CANDIDATES.items():
        method, actual_path, op = operations[key]
        row, access = entries[key], op["x-access"]
        require(method == "GET" and actual_path == path
                and op["security"] == [{"MiniappAccess": []}]
                and access["audience"] == [audience] and row["audiences"] == audience
                and access["policy"] == row["policy"] == audience
                and bool(access["scope"]) and access["scope"] == row["object_scope"], "candidate:" + key)
    return {"matched_method_paths": len(shape), "get_operations": get_count,
            "design_candidates": len(CANDIDATES), "pinned_sources": len(PINS)}


def negative_controls(record, spec, rows, raw):
    checks = []

    def rejected(label, expected_code, func):
        try:
            func()
        except ReviewMismatch as exc:
            require(str(exc) == expected_code, "wrong_control_reason:" + label)
        else:
            raise ReviewMismatch("control_not_rejected:" + label)
        checks.append(label)

    mutations = [
        ("model_relabelled_as_current", ("model_reference",), record["source_baseline"]),
        ("open_read", ("resolution", "read_permit"), True),
        ("false_replaced_by_number", ("resolution", "read_permit"), 0),
        ("integrate", ("resolution", "integration_authorized"), True),
        ("release", ("resolution", "release"), "READY"),
        ("pending_erased", ("historical_model", "pending"), 0),
        ("unknown_erased", ("historical_model", "unknown"), 0),
        ("verifier_counted_as_cases", ("historical_model", "cases"), 78),
        ("model_counted_as_formal", ("formal_g12", "accepted"), 11),
        ("advance_D1", ("downstream", "D1"), "pass"),
        ("advance_D4", ("downstream", "D4"), "pass"),
        ("missing_read_scope", ("read_design_candidates",), ["getStaffOrder"]),
        ("unreviewed_read_scope", ("read_design_candidates",), ["getOwnOrder", "getStaffOrder", "other"]),
        ("mislabel_default_auth", ("main_detail_auth",), "no_renewal"),
        ("invent_real_metric", ("real_measurements_seconds", "mysql_rto"), 0),
    ]
    for label, path, value in mutations:
        altered = copy.deepcopy(record)
        target = altered if len(path) == 1 else altered[path[0]]
        target[path[-1]] = value
        rejected(label, "scope:" + path[0], lambda: check_register(altered))

    rejected("duplicate_status_key", "duplicate_key",
             lambda: register(START + '{"x":0,"x":1}' + END))
    rejected("missing_register", "scope_fence", lambda: register(""))
    altered_rows = [dict(r) for r in rows]
    altered_rows[0]["path"] = "/unreviewed"
    rejected("matrix_path_disagrees", "surface_mismatch", lambda: check_surface(spec, altered_rows))
    rejected("duplicate_matrix_operation", "duplicate_matrix_operation",
             lambda: check_surface(spec, rows + [dict(rows[0])]))
    op_path = CANDIDATES["getOwnOrder"][0]
    altered_spec = copy.deepcopy(spec)
    altered_spec["paths"][op_path]["get"]["x-access"]["audience"] = ["staff"]
    rejected("customer_audience_disagrees", "candidate:getOwnOrder",
             lambda: check_surface(altered_spec, rows))
    staff_rows = [dict(r) for r in rows]
    next(r for r in staff_rows if r["operation_id"] == "getStaffOrder")["object_scope"] = "all_stores"
    rejected("staff_scope_disagrees", "candidate:getStaffOrder", lambda: check_surface(spec, staff_rows))
    changed = dict(raw)
    name = JAVA + "auth/Sessions.java"
    changed[name] += b"\n"
    rejected("source_fingerprint_changed", "source_drift:" + name, lambda: check_pins(changed))
    changed = dict(raw)
    name = JAVA + "web/K2Controller.java"
    changed[name] += b"\n"
    rejected("controller_fingerprint_changed", "source_drift:" + name, lambda: check_pins(changed))
    changed = dict(raw)
    name = JAVA + "service/ServiceRecords.java"
    changed[name] += b"\n"
    rejected("service_fingerprint_changed", "source_drift:" + name, lambda: check_pins(changed))
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="also check in-memory document drift")
    args = parser.parse_args()
    try:
        # Read only a fixed allowlist of repository files. Never open URLs or external evidence.
        raw = {p: (ROOT / p).read_bytes().replace(b"\r\n", b"\n") for p in PINS}
        record = register((ROOT / DOC).read_text(encoding="utf-8"))
        check_register(record)
        check_pins(raw)
        spec = json.loads(raw[SPEC].decode("utf-8"), object_pairs_hook=unique)
        rows = list(csv.DictReader(io.StringIO(raw[MATRIX].decode("utf-8"))))
        result = check_surface(spec, rows)
        result.update(status="scope_record_consistent", release="HOLD", read_permit=False,
                      integration_authorized=False, runtime_operations_executed=0)
        if args.self_test:
            rejected = negative_controls(record, spec, rows, raw)
            result["controls"] = dict(positive=1, rejected=len(rejected), rejected_cases=rejected)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, ValueError, AttributeError, TypeError, KeyError) as exc:
        # No branch can grant permission, including unusable/changed evidence.
        reason = str(exc) if isinstance(exc, ReviewMismatch) else type(exc).__name__
        print(json.dumps(dict(status="review_required", reason=reason, release="HOLD", read_permit=False,
                              integration_authorized=False), sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
