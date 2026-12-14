"""Positive and adversarial synthetic business records; no external input is read."""
import unittest
from dataclasses import replace
from datetime import datetime, timezone

from receipt_oracle import (Admission, Allocation, Clock, ExpectedLeg, Fact, Guard, Handover,
                            Head, Line, LinkedOrder, Marker, Original, PriceLine, Receipt, RecoveryRow,
                            Refund, Reject, Sale, Settlement, Snapshot, Split, cn_day, reconcile as reconcile_scoped)

S = 42
MID = int(datetime(2026, 12, 7, 16, tzinfo=timezone.utc).timestamp()) * 1000
EARLY, LATE, LATER = MID-1, MID+1, MID+86_400_000
REG = LATER + 50_000
CASH = Fact("synthetic-book", "A01-9")
WECHAT = Fact("synthetic-wx", "00142")


def reconcile(data):
    return reconcile_scoped(data, store_id=S)


def fixture(two=True):
    count = 2 if two else 1
    originals, sales, deliveries, admissions, recovered, orders, settlements, markers, heads = ([] for _ in range(9))
    for i in range(count):
        org, new, batch, pay = 10+i, 20+i, 30+i, 40+i
        row = 100+i
        total = (10000, 2000)[i]
        sold = Fact("sale", f"s{i}")
        given = Fact("delivery", f"d{i}")
        units = Line(row, 300+i, 1)
        originals.append(Original(S, org, "product", "normal", "expired", (units,), False, False))
        sales.append(Sale(S, org, sold, EARLY-1000, (PriceLine(*units, total),)))
        deliveries.append(Handover(S, org, given, LATE+1000, (units,)))
        expected = ((ExpectedLeg(51, "cash", 81, 8000), ExpectedLeg(52, "wechat", 82, 2000))
                    if not i else (ExpectedLeg(53, "cash", 81, 2000),))
        admissions.append(Admission(S, org, new, batch, pay, sold, given, expected))
        recovered.append(RecoveryRow(S, org, new, sold, given, EARLY-1000, LATE+1000, REG))
        orders.append(LinkedOrder(S, new, org, "product", "completed"))
        settlements.append(Settlement(S, new, batch, "paid", total))
        markers.append(Marker(S, batch, pay, "expired_product_sale"))
        heads.append(Head(S, new, batch, pay, "initial_settlement", total))
    splits = [Split(S, 30, 40, 51, "cash", 81, 8000), Split(S, 30, 40, 52, "wechat", 82, 2000)]
    clocks = [Clock(S, 30, 40, 51, "cash", 81, EARLY), Clock(S, 30, 40, 52, "wechat", 82, LATE)]
    if two:
        splits.append(Split(S, 31, 41, 53, "cash", 81, 2000))
        clocks.append(Clock(S, 31, 41, 53, "cash", 81, EARLY))
    return Snapshot(tuple(originals), tuple(sales), tuple(deliveries),
                    (Receipt(S,81,"cash",CASH,10000,EARLY), Receipt(S,82,"wechat",WECHAT,2000,LATE)),
                    tuple(admissions),tuple(recovered),tuple(orders),tuple(settlements),tuple(markers),tuple(heads),
                    tuple(splits),tuple(clocks),(Guard(S,81,10000 if two else 8000,5000),Guard(S,82,2000,0)),
                    (Refund(S,20,30,71,5000,LATER),),(Allocation(S,30,71,51,"cash",5000),),
                    frozenset({(S,900)}),frozenset({(S,"cash",Fact("legacy","X-5"))}))


def change(data, name, index=0, **kw):
    seq = list(getattr(data, name))
    seq[index] = seq[index]._replace(**kw)
    return replace(data, **{name: tuple(seq)})


def omit(data, name):
    return replace(data, **{name: getattr(data,name)[1:]})


def duplicate(data, name):
    return replace(data, **{name: getattr(data,name)+(getattr(data,name)[0],)})


def recompute_second(data, amount):
    """Keep every source/line/leg and gross counter consistent to isolate the 1-cent cap case."""
    data = change(data, "sales", 1, lines=(PriceLine(101,301,1,amount),))
    data = change(data, "admissions", 1, legs=(ExpectedLeg(53,"cash",81,amount),))
    data = change(data, "settlements", 1, final_cents=amount)
    data = change(data, "heads", 1, amount=amount)
    data = change(data, "splits", 2, amount=amount)
    return change(data, "guards", gross=8000+amount)


def multi_refund(data):
    # A single event split across two original channels. Only count its header once.
    return replace(data, refunds=(Refund(S,20,30,71,5500,LATER),),
                   allocations=(*data.allocations,Allocation(S,30,71,52,"wechat",500)),
                   guards=(data.guards[0],Guard(S,82,2000,500)))


class Positive(unittest.TestCase):
    def test_cross_midnight_with_shared_receipt(self):
        t = reconcile(fixture())
        self.assertEqual(t.available, {(S,81):0,(S,82):0})
        self.assertEqual(t.paid_by_day, {"2026-12-07":10000,"2026-12-08":2000})
        self.assertEqual(t.refunded_by_day, {"2026-12-09":5000})

    def test_refund_does_not_replenish_single_order(self):
        t = reconcile(fixture(two=False))
        self.assertEqual(t.available[(S,81)], 2000)
        self.assertEqual(t.paid_by_day, {"2026-12-07":8000,"2026-12-08":2000})

    def test_exact_remaining_gross_can_be_shared(self):
        self.assertEqual(reconcile(recompute_second(fixture(),2000)).available[(S,81)], 0)

    def test_split_refund_header_counted_once(self):
        t = reconcile(multi_refund(fixture()))
        self.assertEqual(t.refunded_by_day, {"2026-12-09":5500})
        self.assertEqual(t.available, {(S,81):0,(S,82):0})

    def test_early_date_and_midnight_boundary_are_calendar_days(self):
        self.assertEqual((cn_day(MID-1),cn_day(MID),cn_day(MID+1)),
                         ("2026-12-07","2026-12-08","2026-12-08"))

    def test_trusted_store_is_not_inferred_from_ledger(self):
        with self.assertRaisesRegex(Reject, "wrong store scope"):
            reconcile_scoped(fixture(), store_id=43)

    def test_alipay_can_replace_verified_wechat_not_cash_source(self):
        d = fixture()
        a = d.admissions[0]
        d = change(d,"admissions",legs=(a.legs[0],a.legs[1]._replace(method="alipay")))
        d = change(d,"receipts",1,method="alipay",source=Fact("synthetic-ali","00142"))
        d = change(d,"clocks",1,method="alipay")
        d = change(d,"splits",1,method="alipay")
        self.assertEqual(reconcile(d).paid_by_day, reconcile(fixture()).paid_by_day)

    def test_arrival_and_tender_need_no_invented_common_time(self):
        d = fixture()
        d = change(d,"sales", at=LATE+500)
        d = change(d,"recovered",sale_at=LATE+500)
        self.assertEqual(reconcile(d).paid_by_day,reconcile(fixture()).paid_by_day)


def drop(name, table, why):
    return name, why, lambda d: omit(d,table)


CASES = [
    ("mixed_store_entire_head","wrong store scope",lambda d: change(d,"heads",1,store=43)),
    ("empty_allowlist_no_empty_success","no independently selected admissions",lambda d: replace(d,admissions=())),
    drop("omitted_admission","admissions","unmatched expired order or recovery"),
    drop("lost_recovered_original","recovered","unmatched expired order or recovery"),
    drop("drop_sale_evidence","sales","unmatched sale or handover proof"),
    drop("drop_delivery_evidence","deliveries","unmatched sale or handover proof"),
    drop("drop_actual_linked_order","new_orders","unmatched linked order/settlement"),
    drop("drop_settlement","settlements","unmatched linked order/settlement"),
    drop("drop_marker_keep_other_facts","markers","unmatched admission/marker/head"),
    drop("drop_payment_head","heads","unmatched admission/marker/head"),
    drop("drop_clock_only","clocks","unmatched split clock"),
    drop("drop_leg_keep_clock","splits","unmatched split clock"),
    drop("drop_source_receipt","receipts","unmatched receipt guard"),
    drop("drop_guard","guards","unmatched receipt guard"),
    ("missing_old_custody","legacy custody unknown",lambda d: replace(d,old_or_unresolved=None)),
    ("old_id_conflict","legacy or unresolved anchor",lambda d: replace(d,old_or_unresolved=frozenset({(S,81)}))),
    ("legacy_source_new_row_id","legacy or unresolved anchor",
     lambda d: replace(d,old_or_unresolved_sources=frozenset({(S,"cash",CASH)}))),
    ("same_receipt_registered_again","duplicate canonical source",
     lambda d: replace(d, receipts=d.receipts+(d.receipts[0]._replace(id=99),))),
    ("duplicate_original_allowlist","reused original",lambda d: change(d,"admissions",1,original=10)),
    ("duplicate_sale_allowlist","reused sale",lambda d: change(d,"admissions",1,sale=d.admissions[0].sale)),
    ("duplicate_delivery_allowlist","reused handover",lambda d: change(d,"admissions",1,handover=d.admissions[0].handover)),
    ("duplicate_recovered_order","reused recovered order",lambda d: change(d,"admissions",1,recovered=20)),
    ("duplicate_first_head","reused first payment",lambda d: change(d,"admissions",1,payment=40)),
    ("duplicate_clock","clock identity",lambda d: duplicate(d,"clocks")),
    ("duplicate_split","split identity",lambda d: duplicate(d,"splits")),
    ("negative_id","invalid identity",lambda d: change(d,"receipts",id=-4)),
    ("overflow_store_id","invalid identity",lambda d: change(d,"markers",store=2**64)),
    ("non_external_channel","unusable receipt",lambda d: change(d,"receipts",method="other")),
    ("wallet","unusable receipt",lambda d: change(d,"receipts",method="wallet")),
    ("unnormalized_merchant_reference","unusable receipt",lambda d: change(d,"receipts",1,source=Fact("synthetic-wx"," 00142"))),
    ("unknown_namespace","unusable receipt",lambda d: change(d,"receipts",source=Fact("","A01-9"))),
    ("unconfirmed_sale_status","ineligible original",lambda d: change(d,"originals",state="requested")),
    ("ordinary_cancellation","ineligible original",lambda d: change(d,"originals",state="cancelled")),
    ("out_of_scope_order","ineligible original",lambda d: change(d,"originals",kind="wash_groom")),
    ("out_of_scope_scenario","ineligible original",lambda d: change(d,"originals",scenario="boarding_feed")),
    ("already_booked","ineligible original",lambda d: change(d,"originals",already_paid_or_waived=True)),
    ("coupon_used_elsewhere","ineligible original",lambda d: change(d,"originals",coupon_used_elsewhere=True)),
    ("cross_store_delivery","wrong store scope",lambda d: change(d,"deliveries",store=43)),
    ("wrong_sale_parent","wrong sale/handover/order binding",lambda d: change(d,"sales",original=11)),
    ("wrong_delivery_parent","wrong sale/handover/order binding",lambda d: change(d,"deliveries",original=11)),
    ("same_amount_second_original","wrong sale/handover/order binding",lambda d: change(d,"recovered",order=21)),
    ("moved_delivery_clock","wrong sale/handover/recorded clock",lambda d: change(d,"recovered",handed_at=LATE+999)),
    ("entry_before_receipt","wrong sale/handover/recorded clock",lambda d: change(d,"recovered",recorded_at=EARLY-2000)),
    ("missing_released_reservation","missing goods",lambda d: change(d,"originals",released=())),
    ("delivery_sku_mismatch","line or quantity mismatch",lambda d: change(d,"deliveries",lines=(Line(100,301,1),))),
    ("over_released_units","line or quantity mismatch",lambda d: change(d,"originals",released=(Line(100,300,0),))),
    ("new_order_reverse_link_wrong","broken new order/settlement chain",lambda d: change(d,"new_orders",recovery_of=11)),
    ("same_store_wrong_settlement_parent","broken new order/settlement chain",lambda d: change(d,"settlements",order=21)),
    ("wrong_settlement_amount","broken new order/settlement chain",lambda d: change(d,"settlements",final_cents=9999)),
    ("c2_head_not_m4","wrong marker or payment parent",lambda d: change(d,"heads",kind="supplement_collection")),
    ("missing_first_batch_marker","wrong marker or payment parent",lambda d: change(d,"markers",kind="shared_initial")),
    ("same_store_wrong_head_order","wrong marker or payment parent",lambda d: change(d,"heads",order=21)),
    ("two_cash_splits","invalid first-batch methods",lambda d: change(d,"admissions",legs=(d.admissions[0].legs[0],)*2)),
    ("third_external_channel","invalid first-batch methods",lambda d: change(d,"admissions",legs=d.admissions[0].legs+(ExpectedLeg(54,"alipay",83,100),))),
    ("zero_legs","invalid first-batch methods",lambda d: change(d,"admissions",legs=())),
    ("different_payment_same_receipt","missing/reused admitted split",lambda d: change(d,"admissions",legs=(ExpectedLeg(53,"cash",81,8000),d.admissions[0].legs[1]))),
    ("share_amount_off_by_cent","wrong split or amount",lambda d: change(d,"splits",amount=7999)),
    ("different_anchor_same_channel","wrong split or amount",lambda d: change(d,"splits",anchor=900)),
    ("method_switched","wrong split or amount",lambda d: change(d,"splits",method="alipay")),
    ("wrong_store_clock","wrong store scope",lambda d: change(d,"clocks",store=43)),
    ("wrong_settlement_clock","unmatched split clock",lambda d: change(d,"clocks",settlement=31)),
    ("wrong_payment_clock","unmatched split clock",lambda d: change(d,"clocks",payment=41)),
    ("clock_wrong_anchor","wrong receipt/channel binding",lambda d: change(d,"clocks",anchor=82)),
    ("clock_wrong_method","wrong receipt/channel binding",lambda d: change(d,"clocks",method="wechat")),
    ("header_latest_used_on_earlier_leg","wrong per-split receipt clock",lambda d: change(d,"clocks",at=LATE)),
    ("entry_time_used_on_leg","wrong per-split receipt clock",lambda d: change(d,"clocks",at=REG)),
    ("one_millisecond_drift","wrong per-split receipt clock",lambda d: change(d,"clocks",at=EARLY+1)),
    ("line_actual_total_differs","goods/first payment/splits do not balance",
     lambda d: change(d,"sales",lines=(PriceLine(100,300,1,9999),))),
    ("overshare_one_cent_after_refund","receipt gross cap",lambda d: recompute_second(d,2001)),
    ("incorrect_gross_netting_old_refunds","aggregate does not match gross/refunds",lambda d: change(d,"guards",gross=5000)),
    ("silently_drop_refund_from_guard","aggregate does not match gross/refunds",lambda d: change(d,"guards",refunded=0)),
    ("refund_wrong_order","refund provenance",lambda d: change(d,"refunds",order=21)),
    ("refund_wrong_settlement","refund provenance",lambda d: change(d,"allocations",settlement=31)),
    ("refund_wrong_split","refund provenance",lambda d: change(d,"allocations",split=53)),
    ("refund_wrong_method","refund provenance",lambda d: change(d,"allocations",method="wechat")),
    ("refund_before_actual_receipt","refund provenance",lambda d: change(d,"refunds",at=EARLY-1)),
    ("exceeds_original_leg","original split over-refund",lambda d: change(d,"allocations",amount=8001)),
    ("refund_not_reconciled","refund header/allocation mismatch",lambda d: change(d,"refunds",amount=5001)),
    ("duplicate_refund_header","refund identity",lambda d: duplicate(d,"refunds")),
    ("duplicate_refund_leg","allocation identity",lambda d: duplicate(d,"allocations")),
]


class Negative(unittest.TestCase):
    pass


def negative_case(fn, reason):
    def test(self):
        with self.assertRaises(Reject) as error:
            reconcile(fn(fixture()))
        self.assertEqual(str(error.exception), reason)
    return test


for label, reason, fn in CASES:
    setattr(Negative, "test_" + label, negative_case(fn, reason))


if __name__ == "__main__":
    unittest.main()
