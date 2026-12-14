"""Offline receipt-side reference for a *complete synthetic snapshot* of selected M4 anchors.

Not a writer, provider, query builder or trust oracle. Its inputs are independent, already
normalized source projections. It cannot establish their authority or completeness. No raw
receipt images/links, files, network, persistence, dates from a caller, or application imports.
Legacy rows are not revenue inputs; an overlap with known old or unresolved anchors is fatal.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from typing import NamedTuple


class Reject(ValueError):
    """Diagnostic only. Never expose a reason to a customer or cross-store caller."""


def need(ok, why):
    if not ok:
        raise Reject(why)


def unique(rows, key, why):
    indexed = {}
    for row in rows:
        k = key(row)
        need(k not in indexed, why)
        indexed[k] = row
    return indexed


def pos(n):
    return type(n) is int and 0 < n <= 2**64 - 1


def cents(n):
    # DECIMAL(19,2) in integer minor units. Reject floats and bools.
    return pos(n) and n < 10**19


def moment(n):
    # Milliseconds since epoch. This fixture intentionally limits its clock range.
    return type(n) is int and 0 <= n <= 253402271999999


def cn_day(n):
    # Business rules use the Beijing calendar day, never the 03:00 boarding cutoff.
    instant = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=n)
    return instant.astimezone(timezone(timedelta(hours=8))).date().isoformat()


class Line(NamedTuple):
    original_line: int
    sku: int
    units: int


class PriceLine(NamedTuple):
    original_line: int
    sku: int
    units: int
    actual_cents: int


class Original(NamedTuple):
    store: int
    order: int
    kind: str
    scenario: str
    state: str
    # Observed released reservations; available stock for a new write is a separate writer gate.
    released: tuple[Line, ...]
    already_paid_or_waived: bool
    coupon_used_elsewhere: bool


class Fact(NamedTuple):
    namespace: str
    identity: str


class Sale(NamedTuple):
    store: int
    original: int
    fact: Fact
    at: int
    lines: tuple[PriceLine, ...]


class Handover(NamedTuple):
    store: int
    original: int
    fact: Fact
    at: int
    lines: tuple[Line, ...]


class Receipt(NamedTuple):
    store: int
    id: int
    method: str
    source: Fact
    face_cents: int
    at: int


class ExpectedLeg(NamedTuple):
    split: int
    method: str
    anchor: int
    share_cents: int


class Admission(NamedTuple):
    # Separately supplied allowlist, not a flag inferred from an external reference.
    store: int
    original: int
    recovered: int
    settlement: int
    payment: int
    sale: Fact
    handover: Fact
    legs: tuple[ExpectedLeg, ...]


class RecoveryRow(NamedTuple):
    store: int
    original: int
    order: int
    sale: Fact
    handover: Fact
    sale_at: int
    handed_at: int
    recorded_at: int


class LinkedOrder(NamedTuple):
    store: int
    order: int
    recovery_of: int
    kind: str
    state: str


class Settlement(NamedTuple):
    store: int
    order: int
    settlement: int
    state: str
    final_cents: int


class Head(NamedTuple):
    store: int
    order: int
    settlement: int
    payment: int
    kind: str
    amount: int


class Marker(NamedTuple):
    store: int
    settlement: int
    payment: int
    kind: str


class Split(NamedTuple):
    store: int
    settlement: int
    payment: int
    split: int
    method: str
    anchor: int
    amount: int


class Clock(NamedTuple):
    store: int
    settlement: int
    payment: int
    split: int
    method: str
    anchor: int
    at: int


class Guard(NamedTuple):
    store: int
    anchor: int
    gross: int
    refunded: int


class Refund(NamedTuple):
    store: int
    order: int
    settlement: int
    refund: int
    amount: int
    at: int


class Allocation(NamedTuple):
    store: int
    settlement: int
    refund: int
    split: int
    method: str
    amount: int


@dataclass(frozen=True)
class Snapshot:
    originals: tuple[Original, ...]
    sales: tuple[Sale, ...]
    deliveries: tuple[Handover, ...]
    receipts: tuple[Receipt, ...]
    admissions: tuple[Admission, ...]
    recovered: tuple[RecoveryRow, ...]
    new_orders: tuple[LinkedOrder, ...]
    settlements: tuple[Settlement, ...]
    markers: tuple[Marker, ...]
    heads: tuple[Head, ...]
    splits: tuple[Split, ...]
    clocks: tuple[Clock, ...]
    guards: tuple[Guard, ...]
    refunds: tuple[Refund, ...]
    allocations: tuple[Allocation, ...]
    old_or_unresolved: frozenset[tuple[int, int]]
    old_or_unresolved_sources: frozenset[tuple[int, str, Fact]]


@dataclass(frozen=True)
class Totals:
    available: dict
    paid_by_day: dict
    refunded_by_day: dict


def reconcile(data, *, store_id):
    """Either return all totals for the complete selected scope, or return none."""
    need(pos(store_id), "invalid store scope")
    need(bool(data.admissions), "no independently selected admissions")
    need(isinstance(data.old_or_unresolved, frozenset) and
         isinstance(data.old_or_unresolved_sources, frozenset), "legacy custody unknown")
    for table in (data.originals, data.sales, data.deliveries, data.receipts, data.admissions,
                  data.recovered, data.new_orders, data.settlements, data.markers, data.heads,
                  data.splits, data.clocks, data.guards, data.refunds, data.allocations):
        for row in table:
            need(pos(row.store), "invalid identity")
            need(row.store == store_id, "wrong store scope")
            for col in ("store", "order", "original", "recovered", "recovery_of", "id",
                        "settlement", "payment", "split", "anchor", "refund"):
                if col in row._fields:
                    need(pos(getattr(row, col)), "invalid identity")
    key = lambda r: (r.store, r.settlement, r.payment)
    skey = lambda r: (*key(r), r.split)
    rkey = lambda r: (r.store, r.settlement, r.refund)
    orig = unique(data.originals, lambda r: (r.store, r.order), "original identity")
    sales = unique(data.sales, lambda r: (r.store, r.fact), "sale identity")
    delivery = unique(data.deliveries, lambda r: (r.store, r.fact), "handover identity")
    receipt = unique(data.receipts, lambda r: (r.store, r.id), "anchor identity")
    guard = unique(data.guards, lambda r: (r.store, r.anchor), "guard identity")
    admissions = unique(data.admissions, key, "admission head identity")
    recovery = unique(data.recovered, lambda r: (r.store, r.original), "recovery identity")
    linked = unique(data.new_orders, lambda r: (r.store, r.order), "new order identity")
    batches = unique(data.settlements, lambda r: (r.store, r.settlement), "settlement identity")
    marker = unique(data.markers, key, "marker identity")
    heads = unique(data.heads, key, "head identity")
    splits = unique(data.splits, skey, "split identity")
    clocks = unique(data.clocks, skey, "clock identity")
    by_id = unique(data.splits, lambda r: (r.store, r.split), "ambiguous original split")
    refunds = unique(data.refunds, rkey, "refund identity")
    unique(data.allocations, lambda r: (*rkey(r), r.split), "allocation identity")

    same_origin = unique(data.admissions, lambda r: (r.store, r.original), "reused original")
    same_sale = unique(data.admissions, lambda r: (r.store, r.sale), "reused sale")
    same_delivery = unique(data.admissions, lambda r: (r.store, r.handover), "reused handover")
    expected_link = unique(data.admissions, lambda r: (r.store, r.recovered), "reused recovered order")
    expected_batch = unique(data.admissions, lambda r: (r.store, r.settlement), "reused first settlement")
    unique(data.admissions, lambda r: (r.store, r.payment), "reused first payment")
    source_ids = unique(data.receipts, lambda r: (r.store, r.method, r.source), "duplicate canonical source")
    need(orig.keys() == recovery.keys() == same_origin.keys(), "unmatched expired order or recovery")
    need(sales.keys() == same_sale.keys() and delivery.keys() == same_delivery.keys(),
         "unmatched sale or handover proof")
    need(linked.keys() == expected_link.keys() and batches.keys() == expected_batch.keys() and
         not orig.keys() & linked.keys(), "unmatched linked order/settlement")
    need(admissions.keys() == marker.keys() == heads.keys(), "unmatched admission/marker/head")
    need(splits.keys() == clocks.keys(), "unmatched split clock")
    need(receipt.keys() == guard.keys(), "unmatched receipt guard")
    need(not data.old_or_unresolved.intersection(receipt) and
         not data.old_or_unresolved_sources.intersection(source_ids), "legacy or unresolved anchor")
    for r in data.receipts:
        allowed = {"cash": r"[A-Za-z0-9_-]{1,191}", "wechat": r"[0-9]{1,191}", "alipay": r"[0-9]{1,191}"}
        need(r.method in allowed and isinstance(r.source.namespace, str) and
             re.fullmatch(r"[A-Za-z0-9_-]{1,96}", r.source.namespace) and
             isinstance(r.source.identity, str) and re.fullmatch(allowed[r.method], r.source.identity) and
             pos(r.store) and pos(r.id) and cents(r.face_cents) and moment(r.at), "unusable receipt")
    gross, refunded, per_split_refund = Counter(), Counter(), Counter()
    paid_by_day, refunded_by_day, refund_sum = Counter(), Counter(), Counter()
    covered = set()
    for k, a in admissions.items():
        need(all(pos(i) for i in (a.store, a.original, a.recovered, a.settlement, a.payment))
             and a.original != a.recovered, "invalid binding identity")
        o = orig[(a.store, a.original)]
        rr = recovery[(a.store, a.original)]
        sale = sales[(a.store, a.sale)]
        drop = delivery[(a.store, a.handover)]
        need((o.kind, o.scenario, o.state) == ("product", "normal", "expired") and
             o.already_paid_or_waived is False and o.coupon_used_elsewhere is False, "ineligible original")
        need(all(isinstance(v, str) and v for f in (a.sale, a.handover) for v in f),
             "missing controlled fact identity")
        need(rr.order == a.recovered and sale.original == drop.original == a.original and
             (rr.sale, rr.handover) == (a.sale, a.handover), "wrong sale/handover/order binding")
        need(all(moment(t) for t in (rr.sale_at, rr.handed_at, rr.recorded_at)) and
             rr.sale_at == sale.at and rr.handed_at == drop.at and
             max(sale.at, drop.at) <= rr.recorded_at, "wrong sale/handover/recorded clock")
        released = unique(o.released, lambda l: l.original_line, "duplicate released line")
        sold = unique(sale.lines, lambda l: l.original_line, "duplicate sold line")
        delivered = unique(drop.lines, lambda l: l.original_line, "duplicate delivered line")
        need(sold and sold.keys() == delivered.keys() and sold.keys() <= released.keys(), "missing goods")
        for n, l in sold.items():
            prior, signed = released[n], delivered[n]
            need(all(pos(i) for i in (*prior, *signed, n, l.sku, l.units)) and
                 l.sku == prior.sku == signed.sku and l.units == signed.units and pos(prior.units) and l.units <= prior.units and
                 type(l.actual_cents) is int and 0 <= l.actual_cents < 10**19, "line or quantity mismatch")
        h = heads[k]
        new = linked[(a.store, a.recovered)]
        settle = batches[(a.store, a.settlement)]
        need((new.kind, new.state, new.recovery_of) == ("product", "completed", a.original) and
             cents(settle.final_cents) and (settle.order, settle.state, settle.final_cents) == (new.order, "paid", h.amount),
             "broken new order/settlement chain")
        need(marker[k].kind == "expired_product_sale" and h.kind == "initial_settlement" and
             h.order == rr.order and cents(h.amount), "wrong marker or payment parent")
        need(1 <= len(a.legs) <= 2 and len({leg.method for leg in a.legs}) == len(a.legs),
             "invalid first-batch methods")
        leg_total = 0
        for ex in a.legs:
            sk = (*k, ex.split)
            need(pos(ex.split) and sk in splits and sk not in covered, "missing/reused admitted split")
            covered.add(sk)
            s, clock = splits[sk], clocks[sk]
            need(cents(s.amount) and cents(ex.share_cents) and (s.method, s.anchor, s.amount) ==
                 (ex.method, ex.anchor, ex.share_cents), "wrong split or amount")
            ar = (a.store, ex.anchor)
            need(ar in receipt and receipt[ar].method == ex.method and
                 (clock.method, clock.anchor) == (ex.method, ex.anchor), "wrong receipt/channel binding")
            true_at = receipt[ar].at
            need(moment(clock.at) and clock.at == true_at and true_at <= rr.recorded_at, "wrong per-split receipt clock")
            gross[ar] += s.amount
            paid_by_day[cn_day(true_at)] += s.amount
            leg_total += s.amount
        need(sum(x.actual_cents for x in sold.values()) == h.amount == leg_total,
             "goods/first payment/splits do not balance")
    need(covered == splits.keys(), "orphan payment split")

    for alloc in data.allocations:
        ri = rkey(alloc)
        s = by_id.get((alloc.store, alloc.split))
        r = refunds.get(ri)
        need(r is not None and s is not None and r.settlement == s.settlement and
             r.order == heads[key(s)].order and s.method == alloc.method and cents(alloc.amount) and
             moment(r.at) and clocks[skey(s)].at <= r.at, "refund provenance")
        per_split_refund[skey(s)] += alloc.amount
        need(per_split_refund[skey(s)] <= s.amount, "original split over-refund")
        refunded[(s.store, s.anchor)] += alloc.amount
        refund_sum[ri] += alloc.amount
    for ri, r in refunds.items():
        need(pos(r.refund) and cents(r.amount) and r.amount == refund_sum[ri], "refund header/allocation mismatch")
        refunded_by_day[cn_day(r.at)] += r.amount  # one event, not one header per allocation

    capacity = {}
    for ar, rc in receipt.items():
        g = guard[ar]
        need(type(g.gross) is int and type(g.refunded) is int and
             (g.gross, g.refunded) == (gross[ar], refunded[ar]), "aggregate does not match gross/refunds")
        need(0 <= refunded[ar] <= gross[ar] <= rc.face_cents, "receipt gross cap")
        capacity[ar] = rc.face_cents - gross[ar]  # refund never restores allocation capacity
    return Totals(capacity, dict(paid_by_day), dict(refunded_by_day))
