"""Read-only M6 practice check. Neither authenticates evidence nor grants a release."""
import argparse
import csv
import io
import json
import re
import stat
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

BASE = "75f051d0fba8456160112dbb0cc626d79ea4f333"
ENDS = ("customer", "staff")
FIELDS = ("subject appid category privacy agreement purpose api_domain media_use "
          "experience shortest_path device build version").split()
DAYS = ("day store date status owner_ref sample_check unexplained stop_event "
        "interruption incident_ref fix_ref").split()
FACTS = "source store order batch event kind channel object occurred_at registered_at value".split()
# The Windows bit is defined by stat on supported Python versions; retaining its
# value as a compatibility fallback does not require st_file_attributes on POSIX.
WINDOWS_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
RECORDED_CHANNELS = ("cash", "wechat", "alipay", "other", "wallet")
SIMULATED_CHANNEL = "offline"
CATEGORIES = ("appointment", "completion", "receipt", "refund", "balance", "stock")
FLOW = {
    "not_run": ("uploaded",), "uploaded": ("submitted",),
    "submitted": ("needs_more", "approved", "rejected"),
    "needs_more": ("supplemented",),
    "supplemented": ("needs_more", "approved", "rejected"),
    "approved": (), "rejected": (),
}


class Invalid(ValueError):
    """Messages contain only the field/stage, never supplied values."""


class InvalidArguments(Exception):
    """Argument parsing failed; no parser-supplied diagnostic is needed."""


class SilentArguments(argparse.ArgumentParser):
    def error(self, _message):
        # Do not print the parser's diagnostic; it may include user input.
        raise InvalidArguments


def check(ok, stage):
    if not ok:
        raise Invalid(stage)


def regular_input(st):
    return (stat.S_ISREG(st.st_mode)
            and not (getattr(st, "st_file_attributes", 0) & WINDOWS_REPARSE_POINT)
            and 0 < st.st_size <= 2_000_000)


def text(root, filename):
    path = root / filename
    check(regular_input(path.lstat()), "file_type_or_size")
    return path.read_text(encoding="utf-8-sig")


def distinct(pairs):
    check(len(pairs) == len(dict(pairs)), "duplicate_key")
    return dict(pairs)


def shape(row, names):
    return isinstance(row, dict) and set(row) == set(names)


def read_end(raw, end):
    row = json.loads(raw, object_pairs_hook=distinct)
    check(shape(row, "format source audience batch pair_ref status refs events".split())
          and row["format"] == "M6.1-sim-v1" and row["source"] == BASE
          and row["audience"] == end, end + "_identity")
    refs, events, batch = row["refs"], row["events"], row["batch"]
    check(shape(refs, FIELDS) and type(events) is list and len(events) <= 48,
          end + "_fields")
    if row["status"] == "not_run":
        check(batch is None and row["pair_ref"] is None and not events
              and all(v is None for v in refs.values()), end + "_empty")
        return row
    check(type(batch) is str and re.fullmatch("B[0-9]{4}", batch)
          and row["pair_ref"] == f"SIM.{batch}.shared.pair", end + "_pair")
    for field in FIELDS:
        check(refs[field] == f"SIM.{batch}.{end}.{field}", end + "_refs")
    previous = "not_run"
    for i, event in enumerate(events, 1):
        check(shape(event, ("state", "ref")) and event["state"] in FLOW[previous],
              end + "_sequence")
        previous = event["state"]
        check(event["ref"] == f"SIM.{batch}.{end}.{i:02}.{previous}", end + "_receipt")
    check(previous == row["status"], end + "_status")
    return row


def read_csv(raw, fields):
    reader = csv.reader(io.StringIO(raw, newline=""), strict=True)
    check(next(reader, None) == fields, "csv_header")
    for values in reader:
        check(len(values) == len(fields), "csv_fields")
        yield dict(zip(fields, values))


def time_of(s):
    check(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+08:00", s),
          "beijing_timestamp")
    return datetime.fromisoformat(s)


def coverage_by_category(ledger, newpet):
    """A synthetic exercise check, not a minimum real-store activity threshold."""
    report = {}
    for kind in CATEGORIES:
        rows = [r for r in ledger.values() if r["kind"] == kind]
        matches = [r for r in rows if newpet.get(r["event"]) == r]
        report[kind] = dict(ledger_rows=len(rows),
                            newpet_rows=sum(r["kind"] == kind for r in newpet.values()),
                            matched_rows=len(matches),
                            matched_days=len({r["occurred_at"][:10] for r in matches}))
    return report


def pilot(days, facts):
    check(len(days) == 7, "seven_rows")
    for i, row in enumerate(days, 1):
        check(row["day"] == f"D{i}", "day_order")
    if all(day["status"] == "not_run" for day in days):
        check(not facts and all(not d[f] for d in days for f in DAYS
                                if f not in ("day", "status")), "empty_days")
        return "not_run", 0, None, coverage_by_category({}, {})
    dates, store, hold = set(), days[0]["store"], False
    start = date.fromisoformat(days[0]["date"])
    for i, d in enumerate(days):
        iso = (start + timedelta(days=i)).isoformat()
        check(d["date"] == iso and d["status"] == "simulated" and d["store"] == store
              and re.fullmatch("S[0-9]{4}", store)
              and re.fullmatch("R[0-9]{4}", d["owner_ref"]), "day_identity")
        dates.add(iso)
        check(d["sample_check"] in ("enough", "insufficient")
              and re.fullmatch("0|[1-9][0-9]{0,5}", d["unexplained"])
              and d["stop_event"] in ("no", "access", "wrong", "duplicate", "loss", "unusable")
              and d["interruption"] in ("yes", "no")
              and re.fullmatch("I[0-9]{4}|", d["incident_ref"])
              and re.fullmatch("F[0-9]{4}|", d["fix_ref"]), "day_fields")
        incident = d["unexplained"] != "0" or d["stop_event"] != "no" or d["interruption"] == "yes"
        check((not incident and not d["fix_ref"]) or d["incident_ref"], "incident_ref")
        hold |= incident or d["sample_check"] != "enough" or bool(d["incident_ref"])
    by_source = {"ledger": {}, "newpet": {}}
    totals = {k: Counter() for k in by_source}
    covered = set()
    for f in facts:
        src, kind, channel = f["source"], f["kind"], f["channel"]
        check(src in by_source and f["store"] == store and all(
            re.fullmatch(prefix + "[0-9]{4}", f[name]) for prefix, name in (
                ("O", "order"), ("B", "batch"), ("E", "event"), ("X", "object"))),
            "fact_identity")
        happened = time_of(f["occurred_at"])
        day = happened.date().isoformat()
        check(day in dates and time_of(f["registered_at"]) >= happened, "fact_time")
        check(re.fullmatch("-?[1-9][0-9]{0,11}", f["value"]), "integer_units")
        value = int(f["value"])
        if kind in ("receipt", "refund"):
            check((channel in RECORDED_CHANNELS or channel == SIMULATED_CHANNEL)
                  and value > 0, "money")
        else:
            check(channel == "none" and (kind in ("stock", "balance")
                  or (kind in ("appointment", "completion") and value == 1)), "measure")
        check(f["event"] not in by_source[src], "duplicate_fact")
        by_source[src][f["event"]] = {k: v for k, v in f.items()
                                     if k not in ("source", "registered_at")}
        totals[src][day, kind, channel, f["object"]] += value
        covered.add(day)
    same_totals = totals["ledger"] == totals["newpet"]
    if by_source["ledger"] != by_source["newpet"]:
        state = "mismatch"
    elif not same_totals or covered != dates or hold:
        state = "hold"
    else:
        state = "simulation_matched"
    return state, len(covered), same_totals, coverage_by_category(**by_source)


def inspect(root, templates=False):
    docs = [read_end(text(root, end + ".json"), end) for end in ENDS]
    statuses = {d["audience"]: d["status"] for d in docs}
    pairs = {d["pair_ref"] for d in docs if d["pair_ref"] is not None}
    check(len(pairs) <= 1, "pair_mismatch")
    days = list(read_csv(text(root, "pilot-days.csv"), DAYS))
    facts = list(read_csv(text(root, "pilot-facts.csv"), FACTS))
    pilot_state, n, same_totals, coverage = pilot(days, facts)
    covered = all(c["matched_days"] == 7 for c in coverage.values())
    blank = all(s == "not_run" for s in statuses.values()) and pilot_state == "not_run"
    paired = all(s == "approved" for s in statuses.values())
    if templates:
        check(blank, "not_blank")
    complete = paired and pilot_state == "simulation_matched" and covered
    # This count is for fixture rows, not unique business events or actual receipts.
    channel_counts = {"SIMULATED_CHANNEL": sum(f["channel"] == SIMULATED_CHANNEL for f in facts)}
    result = dict(simulated_status=statuses, simulated_pair_complete=paired,
                  channel_classification_counts=channel_counts,
                  pilot_check=pilot_state, days_with_facts=n, source_rows=len(facts),
                  daily_totals_equal=same_totals, coverage_by_category=coverage,
                  suite_coverage_complete=covered, simulation_exercise_complete=complete,
                  blank_templates=blank)
    return result, 0 if templates or complete else 2


def main():
    parser = SilentArguments(prog="review_intake.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("--templates", action="store_true", help="expect four blank templates")
    try:
        args = parser.parse_args()
        result, code = inspect(Path(__file__).resolve().parent, args.templates)
    except InvalidArguments:
        result, code = {"input_error": "invalid_cli_arguments"}, 2
    except Invalid as exc:
        result, code = {"input_error": str(exc)}, 1
    except (ValueError, OSError, csv.Error, RecursionError, OverflowError):
        result, code = {"input_error": "unreadable_or_invalid"}, 1
    if "input_error" in result:
        result.update(suite_coverage_complete=False, simulation_exercise_complete=False)
    result.update(mode="simulation_only", real_pilot_days=0, official_review_verified=False,
                  release_ready=False, submission_authorized=False, release_authorized=False)
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
