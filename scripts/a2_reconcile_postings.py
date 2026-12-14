#!/usr/bin/env python3
"""Build a baseline-only A2 accounting oracle from an isolated, independently verified fixture."""
import argparse
import csv
import hashlib
import json
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

DAYS = (1, 7, 31)
ROLES = ("staff_self", "owner_store", "owner_staff")
MONEY_FIELDS = ("consumption_paid", "consumption_refunded", "net_consumption", "recharge_paid")
ORACLE_HEADER = ("role", "days", *MONEY_FIELDS)
BASELINE_KINDS = {"initial_settlement": "C1", "supplement_collection": "C2"}
ZONE = ZoneInfo("Asia/Shanghai")
MAX_ID = 2**64 - 1
MAX_CENTS = 10**19 - 1
ID = re.compile(r"[1-9][0-9]{0,19}")
MONEY = re.compile(r"(0|[1-9][0-9]{0,16})\.[0-9]{2}")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")
PAYMENT_KEY = ("store_id", "order_id", "settlement_id", "payment_record_id")


class Rejected(ValueError):
    """Evidence problems report field names and row positions, not source values."""


def need(ok, message):
    if not ok:
        raise Rejected(message)


def parse_json(raw):
    def unique(pairs):
        need(len(pairs) == len(dict(pairs)), "duplicate JSON field")
        return dict(pairs)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def shape(d, fields, label):
    need(isinstance(d, dict) and d.keys() == set(fields), f"{label}: unexpected fields")


def ident(s, label):
    need(isinstance(s, str) and ID.fullmatch(s) and int(s) <= MAX_ID, f"{label}: invalid unsigned ID")
    return s


def gross(s, label):
    need(isinstance(s, str) and MONEY.fullmatch(s), f"{label}: expected decimal amount")
    cents = int(s.replace(".", ""))
    need(cents > 0, f"{label}: posting amount must be positive")
    return cents


def amount(cents):
    need(abs(cents) <= MAX_CENTS, "total is outside the frozen API money range")
    major, minor = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{major}.{minor:02d}"


def utc_value(s, label):
    need(isinstance(s, str) and TIMESTAMP.fullmatch(s), f"{label}: expected UTC timestamp with milliseconds")
    try:
        dt = datetime.fromisoformat(s[:-1] + "+00:00")
    except ValueError:
        raise Rejected(f"{label}: invalid UTC timestamp") from None
    need(dt.year >= 1000, f"{label}: timestamp is outside the database range")
    return dt


def row_iter(rows, label, fields):
    need(isinstance(rows, list), f"{label}: expected array")
    for i, row in enumerate(rows, 1):
        at = f"{label} row {i}"
        shape(row, ("store_id", *fields), at)
        yield row, at


def classify(raw, snapshot_raw, store_id):
    """Boundary for an independent C1/C2 proof provider; not an M4 classifier."""
    obj = parse_json(raw)
    shape(obj, ("format", "scope", "snapshot_sha256", "payments"), "source authority")
    need(obj["format"] == "newpet.a2.payment-authority.v1" and obj["scope"] == "synthetic_c1_c2_only",
         "source authority: not a baseline fixture shape")
    need(obj["snapshot_sha256"] == hashlib.sha256(snapshot_raw).hexdigest(),
         "source authority: snapshot bytes differ")
    approved = {}
    for row, at in row_iter(obj["payments"], "source authority payment", (*PAYMENT_KEY[1:], "lane")):
        key = tuple(ident(row[f], at + ":"+f) for f in PAYMENT_KEY)
        need(key[0] == store_id and key not in approved, at + ": out-of-store or duplicate binding")
        lane = row["lane"]
        need(lane in ("C1", "C2"), at + ": unverified or non-baseline source")
        approved[key] = lane
    return approved


def observations(snapshot_raw, authority_raw, staff_self, owner_staff):
    """Normalize one same-store snapshot to independent events with current persisted attribution."""
    body = parse_json(snapshot_raw)
    shape(body, ("format", "store_id", "staff", "orders", "settlements", "payments", "refunds", "recharges"),
          "snapshot")
    need(body["format"] == "newpet.a2.baseline-postings.v1", "snapshot: wrong format")
    store_id = ident(body["store_id"], "snapshot store_id")
    allowed = classify(authority_raw, snapshot_raw, store_id)

    def rows(name, *fields):
        for row, at in row_iter(body[name], name, fields):
            need(ident(row["store_id"], at + ":store_id") == store_id, at + ": foreign-store row")
            yield row, at

    staff = set()
    for row, at in rows("staff", "staff_id"):
        i = ident(row["staff_id"], at + ":staff_id")
        need(i not in staff, at + ": duplicate staff")
        staff.add(i)
    for i in (staff_self, owner_staff):
        need(ident(i, "report staff_id") in staff, "report staff is outside the fixture roster")

    attributed = {}
    for row, at in rows("orders", "order_id", "order_performance_staff_id"):
        i = ident(row["order_id"], at + ":order_id")
        need(i not in attributed, at + ": duplicate order")
        who = row["order_performance_staff_id"]
        if who is not None:
            need(ident(who, at + ":order_performance_staff_id") in staff, at + ": unresolved attribution")
        attributed[i] = who

    orders = {}
    for row, at in rows("settlements", "order_id", "settlement_id"):
        i = ident(row["settlement_id"], at + ":settlement_id")
        parent = ident(row["order_id"], at + ":order_id")
        need(i not in orders and parent in attributed, at + ": duplicate settlement or missing order")
        orders[i] = parent

    expected_keys = set(allowed)
    signatures = (
        ("payments", "payment_record_id", "total_payment_amount", "payment_occurred_at", ("record_kind",)),
        ("refunds", "refund_record_id", "refund_requested_amount", "refunded_at", ()),
        ("recharges", "recharge_id", "recharge_paid_amount", "occurred_at", ()),
    )
    for lane, (name, pk, monetary, clock, more) in enumerate(signatures):
        links = ("staff_id",) if lane == 2 else ("order_id", "settlement_id")
        seen = set()
        for row, at in rows(name, pk, monetary, clock, *links, *more):
            i = ident(row[pk], at + ":"+pk)
            need(i not in seen, at + ": duplicate posting")
            seen.add(i)
            if lane == 2:
                who = ident(row["staff_id"], at + ":staff_id")
                need(who in staff, at + ": missing recharge actor")
            else:
                parent = ident(row["order_id"], at + ":order_id")
                batch = ident(row["settlement_id"], at + ":settlement_id")
                need(orders.get(batch) == parent, at + ": posting does not match original order and settlement")
                who = attributed[parent]
                if lane == 0:
                    key = (store_id, parent, batch, i)
                    kind = row["record_kind"]
                    need(isinstance(kind, str) and kind in BASELINE_KINDS
                         and allowed.get(key) == BASELINE_KINDS[kind], at + ": no exact baseline payment authority")
                    expected_keys.remove(key)
            yield lane, who, utc_value(row[clock], at), gross(row[monetary], at)
    need(not expected_keys, "source authority: fixture is missing an independently registered payment head")


def windows(date_to):
    need(isinstance(date_to, str) and DAY.fullmatch(date_to), "invalid report date")
    try:
        last = date.fromisoformat(date_to)
        end = datetime.combine(last+timedelta(days=1), time.min, ZONE).astimezone(timezone.utc)
        first = {span: datetime.combine(last-timedelta(days=span-1), time.min, ZONE).astimezone(timezone.utc)
                 for span in DAYS}
    except (ValueError, OverflowError):
        raise Rejected("invalid report date or boundary") from None
    need(first[31].year >= 1000, "fixture period extends outside the database range")
    return first, end


def reconcile(snapshot_raw, authority_raw, date_to, staff_self, owner_staff):
    first, end = windows(date_to)
    controls = {"staff_self": staff_self, "owner_store": None, "owner_staff": owner_staff}
    sums = {(role, days): [0, 0, 0] for role in ROLES for days in DAYS}
    for category, staff, at, cents in observations(snapshot_raw, authority_raw, staff_self, owner_staff):
        # Validate the entire independent source before trusting any selected date/staff total.
        if first[31] <= at < end:
            for role, selector in controls.items():
                if role != "owner_store" and staff != selector:
                    continue
                for days in DAYS:
                    if at >= first[days]:
                        sums[role, days][category] += cents
    result = []
    for (role, days), (paid, refund, recharge) in sums.items():
        result.append((role, days, amount(paid), amount(refund), amount(paid-refund), amount(recharge)))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("snapshot", type=Path)
    cli.add_argument("source_authority", type=Path)
    cli.add_argument("--date-to", required=True, help="fixture's ending Beijing calendar date")
    cli.add_argument("--staff-self", required=True, help="synthetic employee's ID")
    cli.add_argument("--owner-staff", required=True, help="same-store employee selected by synthetic owner")
    args = cli.parse_args()
    try:
        oracle = reconcile(args.snapshot.read_bytes(), args.source_authority.read_bytes(), args.date_to,
                           args.staff_self, args.owner_staff)
    except Rejected as exc:
        print(f"HOLD: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError, RecursionError):
        print("HOLD: fixture evidence could not be read or parsed", file=sys.stderr)
        return 1
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(ORACLE_HEADER)
    out.writerows(oracle)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
