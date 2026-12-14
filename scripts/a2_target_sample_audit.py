#!/usr/bin/env python3
"""Audit redacted, synthetic A2 capture files offline. Never queries a service or approves release."""
import argparse
import csv
import hashlib
import io
import itertools
import json
import math
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ENGINES = ("8.0", "8.4")
ROLES = ("staff_self", "owner_store", "owner_staff")
DAYS = (1, 7, 31)
METHOD = {"staff_self": ("getOwnPerformance", "none"),
          "owner_store": ("getStorePerformance", "none"),
          "owner_staff": ("getStorePerformance", "fixture_staff")}
AMOUNTS = ("consumption_paid", "consumption_refunded", "net_consumption", "recharge_paid")
ORACLE = ("role", "days", *AMOUNTS)
SAMPLES = ("slot", "run_sha256", "request_ref", "actor_role", "operation", "staff_filter", "date_from",
           "date_to", "clock_ref", "start_us", "end_us", "http", "cache_control", *AMOUNTS,
           "app_boot_ref", "db_boot_ref", "first_authenticated_report")
PREREG = ("slot", "engine", "role", "days", "stage", "lane", "peer", "operation", "staff_filter")
HEX = re.compile(r"[0-9a-f]{64}")
MONEY = re.compile(r"(0|[1-9][0-9]{0,16})\.[0-9]{2}")
SMONEY = re.compile(r"-?(0|[1-9][0-9]{0,16})\.[0-9]{2}")
COUNT = re.compile(r"0|[1-9][0-9]{0,18}")


class Rejected(ValueError):
    """Errors contain schema/position or generated slot IDs, never arbitrary captured values."""


def need(ok, note):
    if not ok:
        raise Rejected(note)


def plan():
    """One fixed, pre-registrable tranche. A dual request has a separate opposite-role peer."""
    for engine, role, days in itertools.product(ENGINES, ROLES, DAYS):
        for stage, repeats in (("solo", 100), ("dual", 100), ("cold", 5)):
            for i in range(1, repeats + 1):
                base = f"{engine}/{role}/{days}/{stage}/{i:03}"
                lanes = ("primary", "companion") if stage == "dual" else ("primary",)
                for lane in lanes:
                    actual_role = role if lane == "primary" else (
                        "owner_store" if role == "staff_self" else "staff_self")
                    peer = (base + ("/primary" if lane == "companion" else "/companion")
                            if stage == "dual" else "")
                    yield (base + "/" + lane, engine, actual_role, days, stage, lane, peer,
                           *METHOD[actual_role])


def unique_json(raw):
    def pairs(xs):
        need(len(xs) == len(dict(xs)), "duplicate manifest key")
        return dict(xs)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs)


def read_manifest(raw, oracle_bytes):
    m = unique_json(raw)
    need(isinstance(m, dict) and set(m) == {"format", "app_commit", "source_mapping_sha256",
         "fixture_sha256", "oracle_sha256", "targets", "date_to"}, "manifest shape")
    need(m["format"] == "newpet.a2.tranche1" and isinstance(m["app_commit"], str)
         and re.fullmatch(r"[0-9a-f]{40}", m["app_commit"]), "manifest format/commit")
    for key in ("source_mapping_sha256", "fixture_sha256", "oracle_sha256"):
        need(isinstance(m[key], str) and HEX.fullmatch(m[key]), "manifest " + key)
    need(hashlib.sha256(oracle_bytes).hexdigest() == m["oracle_sha256"], "independent oracle digest")
    need(isinstance(m["date_to"], str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", m["date_to"]),
         "manifest date_to")
    last = date.fromisoformat(m["date_to"])
    need(isinstance(m["targets"], dict) and set(m["targets"]) == set(ENGINES), "both engine profiles")
    for series in ENGINES:
        target = m["targets"][series]
        need(isinstance(target, dict) and set(target) == {"version", "profile_sha256", "clock_ref"}
             and isinstance(target["version"], str)
             and re.fullmatch(re.escape(series) + r"\.(0|[1-9][0-9]*)", target["version"])
             and all(isinstance(target[k], str) and HEX.fullmatch(target[k]) for k in ("profile_sha256", "clock_ref")),
             "exact engine version/profile")
    return last, {s: m["targets"][s]["clock_ref"] for s in ENGINES}


def read_csv(raw, fields):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    need(next(reader, []) == list(fields), "CSV header (exact ordered schema required)")
    for line, values in enumerate(reader, 2):
        need(len(values) == len(fields), f"CSV field count at row {line}")
        yield dict(zip(fields, values))


def amounts(row, ref):
    values = tuple(row[k] for k in AMOUNTS)
    for key, s in zip(AMOUNTS, values):
        rule = SMONEY if key == "net_consumption" else MONEY
        need(rule.fullmatch(s), ref + ": invalid amount")
    cents = [int(s.replace(".", "")) for s in values]
    need(cents[0] - cents[1] == cents[2], ref + ": accounting identity")
    return cents


def audit(manifest, oracle, samples):
    last, clocks = read_manifest(manifest, oracle)
    run = hashlib.sha256(manifest).hexdigest()
    expected = {}
    for n, row in enumerate(read_csv(oracle, ORACLE), 2):
        key = (row["role"], row["days"])
        need(key in itertools.product(ROLES, map(str, DAYS)) and key not in expected,
             f"unknown/duplicate oracle cell at row {n}")
        expected[key] = amounts(row, f"oracle row {n}")
    need(len(expected) == 9, "missing independent oracle cells")
    specs = {item[0]: item for item in plan()}
    timing, refs, apps, dbs = {}, set(), set(), set()
    primary, cold = defaultdict(list), defaultdict(list)
    for n, row in enumerate(read_csv(samples, SAMPLES), 2):
        slot = row["slot"]
        need(slot in specs and slot not in timing, f"unknown/duplicate slot at row {n}")
        _, engine, role, days, stage, lane, peer, op, flt = specs[slot]
        need(row["run_sha256"] == run, slot + ": unexpected run manifest")
        ref, clk = row["request_ref"], row["clock_ref"]
        need(HEX.fullmatch(ref) and ref not in refs, slot + ": invalid/reused request reference")
        refs.add(ref)
        need(clk == clocks[engine], slot + ": wrong pre-registered clock domain")
        actor = "store_staff" if role == "staff_self" else "merchant_owner"
        need(row["actor_role"] == actor, slot + ": wrong fixture actor")
        need((row["operation"], row["staff_filter"]) == (op, flt), slot + ": route/scope")
        need(row["date_from"] == (last - timedelta(days=days-1)).isoformat()
             and row["date_to"] == last.isoformat(), slot + ": actual requested date range")
        need(row["http"] == "200" and row["cache_control"] == "no-store", slot + ": HTTP/cache")
        need(amounts(row, slot) == expected[role, str(days)], slot + ": ledger mismatch")
        a, b = row["start_us"], row["end_us"]
        need(COUNT.fullmatch(a) and COUNT.fullmatch(b) and int(a) < int(b), slot + ": timer interval")
        start, end = int(a), int(b)
        timing[slot] = (clk, start, end)
        duration = end - start
        app, db, first = (row[k] for k in SAMPLES[-3:])
        if stage == "cold":
            need(HEX.fullmatch(app) and app not in apps and HEX.fullmatch(db)
                 and db not in dbs and first == "1", slot + ": independent cold restart/first report")
            apps.add(app)
            dbs.add(db)
            cold[(engine, role, days)].append((slot, duration))
            if engine == "8.4" and role == "staff_self" and days == 1:
                need(duration <= 2_000_000, slot + ": proposed individual cold budget exceeded")
        else:
            need((app, db, first) == ("", "", ""), slot + ": warm/cold mixed")
            if lane == "primary":
                primary[(engine, role, days, stage)].append(duration)
    if len(timing) != len(specs):
        first = next(k for k in specs if k not in timing)
        raise Rejected(f"missing {len(specs)-len(timing)} planned observations; first={first}")
    # Each primed solo request or intentionally paired group has no other planned request
    # in flight on its target. Unrecorded traffic still needs independent runner logs.
    intervals = defaultdict(list)
    for slot, engine, _, _, stage, lane, peer, _, _ in specs.values():
        if lane != "primary":
            continue
        _, start, end = timing[slot]
        if stage == "dual":
            _, other_start, other_end = timing[peer]
            need(max(start, other_start) < min(end, other_end),
                 slot + ": no positive overlap with companion")
            start, end = min(start, other_start), max(end, other_end)
        intervals[engine].append((start, end, slot))
    for groups in intervals.values():
        last_end = -1
        for start, end, slot in sorted(groups):
            need(start >= last_end, slot + ": unplanned overlap with another group")
            last_end = end

    def pct(values, percent):
        return values[math.ceil(len(values)*percent/100)-1]
    warm = []
    for (engine, role, days, stage), durations in sorted(primary.items()):
        values = sorted(durations)
        budget = 2_000_000 if days == 1 else 3_000_000
        need(pct(values, 95) <= budget, f"{engine}/{role}/{days}/{stage}: warm p95 exceeded")
        warm.append(dict(engine=engine, role=role, days=days, load=stage, n=len(values),
                         p50_us=pct(values, 50), p95_us=pct(values, 95), p99_us=pct(values, 99),
                         max_us=max(values), budget_us=budget))
    return {"status": "CAPTURE_CONSISTENT_ONLY", "release_authorized": False, "run_sha256": run,
            "samples_sha256": hashlib.sha256(samples).hexdigest(),
            "warm_cells": warm, "warm_primary": sum(map(len, primary.values())),
            "companions": sum(v[5] == "companion" for v in specs.values()),
            "cold_individual_us": dict(sorted(pair for group in cold.values() for pair in group)),
            "outside_scope": ["source authority", "target provenance", "authentication/clock/restart trace provenance",
                              "schema upgrade/fresh", "ADD/DROP concurrency", "release sign-off"]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan", help="emit a prespecified slot schedule; not measurements")
    hdr = sub.add_parser("header", help="emit a blank CSV header, no observations")
    hdr.add_argument("file", choices=("oracle", "samples"))
    check = sub.add_parser("audit", help="audit three local synthetic capture files; first violation rejects")
    for arg in ("manifest", "oracle", "samples"):
        check.add_argument(arg, type=Path)
    args = cli.parse_args()
    if args.cmd == "header":
        csv.writer(sys.stdout, lineterminator="\n").writerow(ORACLE if args.file == "oracle" else SAMPLES)
        return 0
    if args.cmd == "plan":
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(PREREG)
        out.writerows(plan())
        return 0
    try:
        print(json.dumps(audit(*(getattr(args, key).read_bytes()
                               for key in ("manifest", "oracle", "samples"))),
                         ensure_ascii=True, separators=(",", ":"), sort_keys=True))
        return 0
    except Rejected as exc:
        print("HOLD: " + str(exc), file=sys.stderr)
    except (OSError, ValueError, TypeError, OverflowError, csv.Error):
        print("HOLD: could not read or parse the three local evidence files", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
