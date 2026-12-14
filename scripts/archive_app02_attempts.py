"""Correlate explicitly sanitized APP-02 evidence. This tool never calls NewPet."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import secrets
from typing import Iterable

MAX_BYTES = 2 * 1024 * 1024
MAX_LINE = 4096
MAX_RECORDS = 10_000

# RequestIdFilter emits UUID v4. Use exact identities, not a timestamp or a business key.
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}",
                   re.IGNORECASE | re.ASCII)
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
# Accept the already-redacted message body from ProblemAdvice, not arbitrary app logs.
_CLASSIFICATION = re.compile(
    r"Dependency unavailable: request_id=(?P<id>[0-9A-Fa-f-]{36}|none), "
    r"status=503, exception_type=(?P<type>[A-Za-z][A-Za-z0-9_]{0,63}), "
    r"sql_state=(?P<state>[0-9A-Z]{5}|none), vendor_code=(?P<code>-?[0-9]{1,10}|none)"
)
_CLASSES = frozenset({
    "CannotAcquireLockException", "CannotCreateTransactionException",
    "CannotGetJdbcConnectionException", "ConcurrencyFailureException",
    "DataAccessResourceFailureException", "DeadlockLoserDataAccessException",
    "Fault", "PessimisticLockingFailureException", "QueryTimeoutException",
    "TransientDataAccessException", "TransientDataAccessResourceException",
})
_KINDS = ("response", "dependency", "transaction")


class EvidenceError(ValueError):
    """Errors are safe to show without formatting the source data."""


@dataclass(frozen=True)
class Classification:
    exception_type: str
    sql_state: str | None
    vendor_code: int | None


@dataclass(frozen=True)
class Event:
    kind: str
    request_id: str | None
    at: str | None = None
    http_status: int | None = None
    operation_ref: str | None = None
    outcome: str | None = None
    dependency: Classification | None = None


def _identity(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and _UUID.fullmatch(value):
        return value.lower()
    raise EvidenceError("expected an opaque UUIDv4 or null")


def _utc(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and _UTC.fullmatch(value):
        try:
            return datetime.fromisoformat(value[:-1] + "+00:00").isoformat().replace("+00:00", "Z")
        except ValueError:
            pass
    raise EvidenceError("expected a valid UTC timestamp or null")


def _unique_json(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise EvidenceError("duplicate JSON field")
        result[key] = value
    return result


def _not_json_constant(_value: str) -> None:
    raise EvidenceError("not a JSON value")


def parse_event(line: str) -> Event:
    try:
        row = json.loads(line, object_pairs_hook=_unique_json, parse_constant=_not_json_constant)
    except (ValueError, RecursionError):
        raise EvidenceError("invalid JSON record") from None
    if not isinstance(row, dict):
        raise EvidenceError("expected a JSON object")
    kind = row.get("kind")
    common = {"kind", "request_id", "at_utc"}
    if kind == "response" and set(row) <= common | {"http_status", "operation_ref"}:
        status = row.get("http_status")
        if status is not None and (type(status) is not int or not 200 <= status <= 599):
            raise EvidenceError("expected a final HTTP status or null")
        return Event(kind, _identity(row.get("request_id")), _utc(row.get("at_utc")),
                     status, _identity(row.get("operation_ref")))
    if kind == "transaction" and set(row) <= common | {"outcome"}:
        value = row.get("outcome")
        if value not in ("committed", "rolled_back", "unknown"):
            raise EvidenceError("expected an explicit transaction outcome")
        return Event(kind, _identity(row.get("request_id")), _utc(row.get("at_utc")), outcome=value)
    raise EvidenceError("unsupported event kind or extra field")


def parse_classification(line: str) -> Event:
    match = _CLASSIFICATION.fullmatch(line)
    if match is None:
        raise EvidenceError("not a sanitized ProblemAdvice classification")
    request = _identity(None if match["id"] == "none" else match["id"])
    vendor_code = None if match["code"] == "none" else int(match["code"])
    if vendor_code is not None and not -(2**31) <= vendor_code < 2**31:
        raise EvidenceError("invalid vendor code")
    if match["type"] not in _CLASSES:
        # Unknown classes contribute missing/conflict evidence without passing arbitrary text through.
        return Event("dependency", request)
    sql_state = None if match["state"] == "none" else match["state"]
    return Event("dependency", request, dependency=Classification(match["type"], sql_state, vendor_code))


def _present(values):
    return {value for value in values if value is not None}


def _only(values):
    return next(iter(values)) if len(values) == 1 else None


def _summarize(events: list[Event]) -> tuple[dict, str | None]:
    responses = [event for event in events if event.kind == "response"]
    statuses = _present(e.http_status for e in responses)
    times = _present(e.at for e in responses)
    operations = _present(e.operation_ref for e in responses)
    notes: list[str] = []
    row = {"http_status": None, "response_at_utc": None, "dependency": None,
           "transaction_outcome": "unknown", "transaction_at_utc": None, "notes": notes}

    # Multiple incompatible representations of one final response may mean the ID was reused.
    # Withhold every cross-source association for this ID in that case.
    if any(len(values) > 1 for values in (statuses, times, operations)):
        notes.append("response_identity_conflict")
        return row, None

    status = _only(statuses)
    row["http_status"] = status
    row["response_at_utc"] = _only(times)
    if status is None:
        notes.append("response_status_unknown")

    classes = {event.dependency for event in events if event.kind == "dependency"}
    classification = _only(classes)
    if len(classes) > 1:
        notes.append("dependency_conflict")
    elif classes and status is not None and status != 503:
        notes.append("dependency_response_conflict")
    elif classification is not None:
        row["dependency"] = {"exception_type": classification.exception_type,
                             "sql_state": classification.sql_state,
                             "vendor_code": classification.vendor_code}
    elif classes or status == 503:
        notes.append("dependency_unknown")

    # HTTP and dependency classifications are not evidence of whether a transaction committed.
    terminal = [e for e in events if e.kind == "transaction" and e.outcome in ("committed", "rolled_back")]
    outcomes = _present(e.outcome for e in terminal)
    outcome_times = _present(e.at for e in terminal)
    if len(outcomes) > 1 or len(outcome_times) > 1:
        notes.append("transaction_conflict")
    elif outcomes:
        row["transaction_outcome"] = _only(outcomes)
        row["transaction_at_utc"] = _only(outcome_times)

    return row, _only(operations)


def correlate(events: Iterable[Event]) -> dict:
    by_id: dict[str, list[Event]] = {}
    unlinked = dict.fromkeys(_KINDS, 0)
    for event in events:
        if event.request_id is None:
            unlinked[event.kind] += 1
        else:
            by_id.setdefault(event.request_id, []).append(event)

    nonce = secrets.token_hex(16)
    operations: dict[str, str] = {}
    attempts = []
    for sequence, evidence in enumerate(by_id.values(), 1):
        row, operation = _summarize(evidence)
        alias = None
        if operation is not None:
            if operation not in operations:
                operations[operation] = f"operation-{nonce}-{len(operations) + 1}"
            alias = operations[operation]
        attempts.append({"attempt": f"attempt-{nonce}-{sequence}", "operation": alias, **row})
    return {"schema": "newpet.app02.offline-archive.v1", "attempts": attempts,
            "unlinked_records": unlinked}


def _read_file(name: str, *, label: str, suffixes: set[str], extract) -> list[Event]:
    path = Path(name)
    if (name.startswith(("\\\\", "//")) or path.is_symlink() or path.suffix.lower() not in suffixes
            or not path.is_file()):
        raise EvidenceError(f"{label}: expected a local evidence file with the documented suffix")
    with path.open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise EvidenceError(f"{label}: file too large")
    try:
        lines = data.decode("utf-8-sig").split("\n")
    except UnicodeDecodeError:
        raise EvidenceError(f"{label}: expected UTF-8") from None
    events = []
    for index, line in enumerate(lines, 1):
        if len(line) > MAX_LINE:
            raise EvidenceError(f"{label} line {index}: record too long")
        if not line.strip(" \t\r"):
            continue
        if len(events) == MAX_RECORDS:
            raise EvidenceError(f"{label}: too many records")
        try:
            events.append(extract(line.removesuffix("\r")))
        except EvidenceError as exc:
            raise EvidenceError(f"{label} line {index}: {exc}") from None
    return events


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, _message):
        # argparse would normally print untrusted argument values verbatim.
        self.exit(2, "APP-02 archive: invalid arguments; see --help\n")


def main() -> int:
    parser = _ArgumentParser(description=__doc__, prog="archive_app02_attempts.py", allow_abbrev=False)
    parser.add_argument("--source", required=True, choices=("sanitized", "synthetic"),
                        help="declare already-sanitized or synthetic input; no original logs")
    parser.add_argument("--events", help="minimal sanitized responses/transactions in UTF-8 NDJSON")
    parser.add_argument("--classifications", help="sanitized ProblemAdvice message bodies only")
    args = parser.parse_args()
    if not (args.events or args.classifications):
        parser.error("no files")
    try:
        events: list[Event] = []
        if args.events:
            events.extend(_read_file(args.events, label="events", suffixes={".ndjson", ".jsonl"},
                                     extract=parse_event))
        if args.classifications:
            events.extend(_read_file(args.classifications, label="classifications", suffixes={".txt", ".log"},
                                     extract=parse_classification))
    except EvidenceError as exc:
        parser.exit(2, f"APP-02 archive: {exc}\n")
    except (OSError, ValueError):
        parser.exit(2, "APP-02 archive: cannot read the supplied evidence file\n")
    print(json.dumps(correlate(events), indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
