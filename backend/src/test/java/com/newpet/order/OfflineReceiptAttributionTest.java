package com.newpet.order;

import static com.newpet.order.OfflineReceiptAttribution.reconcile;
import static com.newpet.order.OfflineReceiptFacts.*;
import static com.newpet.order.OfflineReceiptFacts.Refusal.*;
import static org.junit.jupiter.api.Assertions.*;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;

class OfflineReceiptAttributionTest {
    private static final String STORE = "synthetic-store";
    private static final Instant BEFORE_MIDNIGHT = Instant.parse("2026-12-13T15:59:59.999Z");
    private static final Instant AT_MIDNIGHT = Instant.parse("2026-12-13T16:00:00Z");
    private static final Instant AFTER_MIDNIGHT = Instant.parse("2026-12-13T16:00:00.001Z");
    private static final Instant AT_THREE_AM = Instant.parse("2026-12-13T19:00:00Z");
    private static final Instant HEAD_AT = Instant.parse("2026-12-14T12:00:00Z");
    private static final Instant SOLD_AT = Instant.parse("2026-12-12T06:00:00Z");
    private static final Instant DELIVERED_AT = Instant.parse("2026-12-12T07:00:00Z");
    private static final Instant EXPIRED_AT = Instant.parse("2026-12-13T00:00:00Z");
    private static final Instant OBSERVED = Instant.parse("2026-12-15T00:00:00Z");
    private static final Instant FUTURE = OBSERVED.plusMillis(1);
    private static final List<Goods> GOODS = List.of(new Goods("line-demo", "sku-demo", 2));

    @Test
    void splitsUseTheirOwnBeijingCalendarDaysRatherThanHeadOrDelivery() {
        Fixture f = new Fixture();
        Receipt cash = f.receipt("receipt-a", 'a', Tender.CASH, "100.00", BEFORE_MIDNIGHT);
        Receipt wechat = f.receipt("receipt-b", 'b', Tender.WECHAT, "20.00", AFTER_MIDNIGHT);
        f.recover("a", f.leg(cash, "80.00"), f.leg(wechat, "20.00"));
        var result = reconcile(f.snapshot());

        assertTrue(result.legacy().isEmpty());
        assertEquals(List.of(BEFORE_MIDNIGHT, AFTER_MIDNIGHT),
                result.recovered().stream().map(OfflineReceiptAttribution.RecoveryArrival::actuallyReceivedAt).toList());
        assertEquals(List.of(LocalDate.parse("2026-12-13"), LocalDate.parse("2026-12-14")),
                result.recovered().stream().map(OfflineReceiptAttribution.RecoveryArrival::beijingDay).toList());
        assertEquals(List.of(money("80.00"), money("20.00")),
                result.recovered().stream().map(OfflineReceiptAttribution.RecoveryArrival::gross).toList());
        assertEquals(money("20.00"), result.capacity().get(cash.key()).remainingGross());
    }

    @Test
    void exactMidnightStartsTheDayAndBoardingCutoffDoesNotSplitCashDays() {
        Fixture f = new Fixture();
        Receipt cash = f.receipt("midnight", 'a', Tender.CASH, "60.00", AT_MIDNIGHT);
        Receipt alipay = f.receipt("three-am", 'b', Tender.ALIPAY, "40.00", AT_THREE_AM);
        f.recover("a", f.leg(cash, "60.00"), f.leg(alipay, "40.00"));
        assertEquals(List.of(LocalDate.parse("2026-12-14"), LocalDate.parse("2026-12-14")),
                reconcile(f.snapshot()).recovered().stream()
                        .map(OfflineReceiptAttribution.RecoveryArrival::beijingDay).toList());
    }

    @Test
    void positivelyKnownC1AndC2WithLegacyCashReceiptKeepHeadTime() {
        Fixture f = new Fixture();
        f.legacy(false);
        var result = reconcile(f.snapshot());
        assertEquals(List.of(LegacyFamily.C1, LegacyFamily.C2),
                result.legacy().stream().map(OfflineReceiptAttribution.LegacyArrival::family).toList());
        assertEquals(List.of(money("10.00"), money("3.00")),
                result.legacy().stream().map(OfflineReceiptAttribution.LegacyArrival::gross).toList());
        assertEquals(List.of(LocalDate.parse("2026-12-13"), LocalDate.parse("2026-12-14")),
                result.legacy().stream().map(OfflineReceiptAttribution.LegacyArrival::beijingDay).toList());
        assertTrue(result.recovered().isEmpty());
        assertTrue(result.capacity().isEmpty());
    }

    @Test
    void ordinaryComboPaymentIsStillOneHead() {
        Fixture f = new Fixture();
        OrderKey order = new OrderKey(STORE, "combined-ordinary");
        var head = new HeadKey(order, "combined-batch", "combined-payment");
        f.heads.add(new PostedHead(head, PaymentKind.INITIAL_SETTLEMENT, money("10.00"), AT_MIDNIGHT, List.of(
                new PostedSplit(new SplitKey(head, "combined-wallet"), Tender.WALLET, money("6.00"), null),
                new PostedSplit(new SplitKey(head, "combined-physical"), Tender.ALIPAY, money("4.00"), null))));
        f.legacy.add(new Legacy(head, LegacyFamily.C1));
        var result = reconcile(f.snapshot());
        assertEquals(1, result.legacy().size());
        assertEquals(money("10.00"), result.legacy().getFirst().gross());
        assertTrue(result.recovered().isEmpty());
    }

    @Test
    void positivelyResolvedDistinctC2AndM4CashSourcesCanCoexist() {
        Fixture f = firstRecovery();
        f.legacy(true);
        var result = reconcile(f.snapshot());
        assertEquals(2, result.legacy().size());
        assertEquals(1, result.recovered().size());
        assertEquals(money("80.00"), result.recovered().getFirst().gross());
    }

    @Test
    void unknownCashAliasDoesNotBlockIndependentlyVerifiedAlipay() {
        Fixture f = new Fixture();
        f.legacy(false);
        Receipt alipay = f.receipt("verified-alipay", 'a', Tender.ALIPAY, "20.00", AT_MIDNIGHT);
        f.recover("a", f.leg(alipay, "20.00"));
        assertEquals(1, reconcile(f.snapshot()).recovered().size());
    }

    @Test
    void grossCapacityIsOnlyOriginalFaceLessAllGrossSplits() {
        Fixture f = firstRecovery();
        Receipt cash = f.receipts.getFirst();
        var before = reconcile(f.snapshot()).capacity().get(cash.key());
        assertEquals(money("100.00"), before.faceGross());
        assertEquals(money("80.00"), before.allocatedGross());
        assertEquals(money("20.00"), before.remainingGross());

        // D refund postings are deliberately not a capacity fact. A refund of any size
        // cannot create a new share of the original receipt in this projection.
        f.recover("b", f.leg(cash, "20.00"));
        var after = reconcile(f.snapshot()).capacity().get(cash.key());
        assertEquals(money("100.00"), after.allocatedGross());
        assertEquals(money("0.00"), after.remainingGross());
    }

    @Test
    void stockFactLinesMatchAsImmutableIdentitiesNotListOrder() {
        Fixture f = firstRecovery();
        Recovery r = f.recoveries.getFirst();
        Goods extra = new Goods("line-second", "sku-second", 1);
        List<Goods> forward = List.of(GOODS.getFirst(), extra);
        List<Goods> reverse = List.of(extra, GOODS.getFirst());
        f.recoveries.set(0, new Recovery(r.head(), r.recoveredOrderPointsTo(),
                new ReleasedTimeout(r.timeout().original(), r.timeout().expiredAt(), forward),
                new Sale(r.sale().original(), r.sale().recovered(), r.sale().fact(), r.sale().soldAt(), r.sale().gross(), reverse),
                new Delivery(r.delivery().original(), r.delivery().recovered(), r.delivery().fact(),
                        r.delivery().deliveredAt(), forward)));
        assertEquals(1, reconcile(f.snapshot()).recovered().size());
    }

    @Test
    void largestFrozenDecimalFitsWithoutLongOverflowOrRounding() {
        Fixture f = new Fixture();
        Receipt r = f.receipt("max", 'a', Tender.CASH, "99999999999999999.99", AT_MIDNIGHT);
        f.recover("a", f.leg(r, "99999999999999999.99"));
        assertEquals(money("0.00"), reconcile(f.snapshot()).capacity().get(r.key()).remainingGross());
    }

    @Test
    void snapshotAndProjectionDoNotRetainMutableCollectionAliases() {
        Fixture f = firstRecovery();
        ReceiptKey receipt = f.receipts.getFirst().key();
        Snapshot snapshot = f.snapshot();
        f.heads.clear();
        f.receipts.clear();
        f.splitProofs.clear();
        var result = reconcile(snapshot);
        assertEquals(money("80.00"), result.recovered().getFirst().gross());
        assertThrows(UnsupportedOperationException.class, () -> snapshot.heads().clear());
        assertThrows(UnsupportedOperationException.class, () -> result.capacity().remove(receipt));
        assertThrows(UnsupportedOperationException.class, () -> result.recovered().clear());
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("defensiveCases")
    void refusesToClassifyAnIncompleteOrConflictingFactSet(String name, Refusal reason, Consumer<Fixture> mutation) {
        Fixture f = firstRecovery();
        mutation.accept(f);
        var error = assertThrows(Unreconciled.class, () -> reconcile(f.snapshot()), name);
        assertEquals(reason, error.reason());
        assertEquals(reason.name(), error.getMessage());
    }

    private static Stream<Arguments> defensiveCases() {
        return Stream.of(
            scenario("no positive admission for the head", INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> f.admissions.clear()),
            scenario("no reverse recovery proof", INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> f.recoveries.clear()),
            scenario("legacy and recovery claims disagree", INCOMPLETE_OR_AMBIGUOUS_SOURCE,
                    f -> f.legacy.add(new Legacy(f.heads.getFirst().key(), LegacyFamily.C1))),
            scenario("receipt and binding can never classify unrostered heads", INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> {
                f.admissions.clear();
                f.recoveries.clear();
            }),
            scenario("admission without the posted head", INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> f.heads.clear()),
            scenario("duplicate admission", INCOMPLETE_OR_AMBIGUOUS_SOURCE,
                    f -> f.admissions.add(f.admissions.getFirst())),
            scenario("duplicate verified clock rows", INCOMPLETE_OR_AMBIGUOUS_SOURCE,
                    f -> f.splitProofs.add(f.splitProofs.getFirst())),
            scenario("no authoritative clock row", RECEIPT_MISMATCH, f -> f.splitProofs.clear()),
            scenario("unmatched extra clock is not clipped by projection", INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> {
                SplitProof p = f.splitProofs.getFirst();
                var orphan = new SplitKey(p.split().head(), "unmatched-split");
                f.splitProofs.add(new SplitProof(orphan, p.receipt(), p.canonical(), p.tender(),
                        p.gross(), p.actuallyReceivedAt()));
            }),
            scenario("two splits cannot consume one method within a payment",
                    INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> {
                Receipt otherCash = f.receipt("other-cash", 'b', Tender.CASH, "10.00", AT_MIDNIGHT);
                f.recover("b", f.leg(otherCash, "5.00"), f.leg(otherCash, "5.00"));
            }),
            scenario("a verified delivery fact is unique across recovered orders",
                    INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> {
                f.recover("b", f.leg(f.receipts.getFirst(), "20.00"));
                Recovery r = f.recoveries.get(1);
                Delivery d = r.delivery();
                f.recoveries.set(1, new Recovery(r.head(), r.recoveredOrderPointsTo(), r.timeout(), r.sale(),
                        new Delivery(d.original(), d.recovered(), f.recoveries.getFirst().delivery().fact(),
                                d.deliveredAt(), d.goods())));
            }),
            scenario("no authority receipt row", RECEIPT_MISMATCH, f -> f.receipts.clear()),
            scenario("duplicate receipt identity", INCOMPLETE_OR_AMBIGUOUS_SOURCE,
                    f -> f.receipts.add(f.receipts.getFirst())),
            scenario("two rows for one canonical receipt", INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> {
                Receipt r = f.receipts.getFirst();
                f.receipts.add(new Receipt(new ReceiptKey(STORE, "alternate-id"), r.canonical(),
                        r.faceGross(), r.actuallyReceivedAt()));
            }),
            scenario("store scope is bound independently", SCOPE_MISMATCH, f -> f.store = "different-store"),
            scenario("foreign canonical receipt source", SCOPE_MISMATCH, f -> {
                Receipt r = f.receipts.getFirst();
                f.receipts.set(0, new Receipt(r.key(),
                        new CanonicalReceipt("different-store", r.canonical().tender(),
                                r.canonical().namespace(), r.canonical().fingerprint()),
                        r.faceGross(), r.actuallyReceivedAt()));
            }),
            scenario("unmatched original order reverse link", EXPIRED_SALE_MISMATCH, f -> {
                Recovery r = f.recoveries.getFirst();
                f.recoveries.set(0, new Recovery(r.head(), new OrderKey(STORE, "different-origin"),
                        r.timeout(), r.sale(), r.delivery()));
            }),
            scenario("payment head cannot be used in place of the exact settlement", INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> {
                Admission a = f.admissions.getFirst();
                f.admissions.set(0, new Admission(new HeadKey(a.head().order(), "unmatched-batch", a.head().payment()),
                        a.original(), a.saleFact(), a.deliveryFact()));
            }),
            scenario("split proof from another settlement is not accepted", RECEIPT_MISMATCH, f -> {
                SplitProof p = f.splitProofs.getFirst();
                HeadKey parent = p.split().head();
                var different = new HeadKey(parent.order(), "different-batch", parent.payment());
                f.splitProofs.set(0, new SplitProof(new SplitKey(different, p.split().split()), p.receipt(),
                        p.canonical(), p.tender(), p.gross(), p.actuallyReceivedAt()));
            }),
            scenario("only first payment heads belong to recovery", INCOMPLETE_OR_AMBIGUOUS_SOURCE, f -> {
                PostedHead original = f.heads.getFirst();
                f.heads.set(0, new PostedHead(original.key(), PaymentKind.SUPPLEMENT_COLLECTION, original.gross(),
                        original.headOccurredAt(), original.splits()));
            }),
            scenario("delivery on a different order is not delivery proof", EXPIRED_SALE_MISMATCH, f -> {
                Recovery r = f.recoveries.getFirst();
                Delivery d = r.delivery();
                f.recoveries.set(0, new Recovery(r.head(), r.recoveredOrderPointsTo(), r.timeout(), r.sale(),
                        new Delivery(d.original(), new OrderKey(STORE, "not-our-order"), d.fact(), d.deliveredAt(), d.goods())));
            }),
            scenario("expired order already has a posted payment", EXPIRED_SALE_MISMATCH, f -> {
                OrderKey original = f.recoveries.getFirst().timeout().original();
                var key = new HeadKey(original, "ordinary-settlement", "ordinary-head");
                f.heads.add(legacyHead(key, PaymentKind.INITIAL_SETTLEMENT, "1.00", BEFORE_MIDNIGHT, null));
                f.legacy.add(new Legacy(key, LegacyFamily.C1));
            }),
            scenario("delivery quantities do not match released goods", EXPIRED_SALE_MISMATCH, f -> {
                Recovery r = f.recoveries.getFirst();
                Delivery d = r.delivery();
                f.recoveries.set(0, new Recovery(r.head(), r.recoveredOrderPointsTo(), r.timeout(), r.sale(),
                        new Delivery(d.original(), d.recovered(), d.fact(), d.deliveredAt(),
                                List.of(new Goods("line-demo", "sku-demo", 1)))));
            }),
            scenario("sale amount must equal immutable posted head", EXPIRED_SALE_MISMATCH, f -> {
                Recovery r = f.recoveries.getFirst();
                Sale s = r.sale();
                f.recoveries.set(0, new Recovery(r.head(), r.recoveredOrderPointsTo(), r.timeout(),
                        new Sale(s.original(), s.recovered(), s.fact(), s.soldAt(), money("79.99"), s.goods()),
                        r.delivery()));
            }),
            scenario("delivery fact is still in the future", EXPIRED_SALE_MISMATCH, f -> {
                Recovery r = f.recoveries.getFirst();
                Delivery d = r.delivery();
                f.recoveries.set(0, new Recovery(r.head(), r.recoveredOrderPointsTo(), r.timeout(), r.sale(),
                        new Delivery(d.original(), d.recovered(), d.fact(), FUTURE, d.goods())));
            }),
            scenario("receipt is not actually received within snapshot", RECEIPT_MISMATCH, f -> {
                Receipt r = f.receipts.getFirst();
                f.receipts.set(0, new Receipt(r.key(), r.canonical(), r.faceGross(), FUTURE));
            }),
            scenario("different canonical source authority is not interchangeable", RECEIPT_MISMATCH, f -> {
                SplitProof p = f.splitProofs.getFirst();
                var source = new CanonicalReceipt(STORE, p.tender(), "different-namespace", p.canonical().fingerprint());
                f.splitProofs.set(0, new SplitProof(p.split(), p.receipt(), source,
                        p.tender(), p.gross(), p.actuallyReceivedAt()));
            }),
            scenario("one millisecond mismatch is not actual receipt time", RECEIPT_MISMATCH, f -> {
                SplitProof p = f.splitProofs.getFirst();
                f.splitProofs.set(0, new SplitProof(p.split(), p.receipt(), p.canonical(),
                        p.tender(), p.gross(), p.actuallyReceivedAt().plusMillis(1)));
            }),
            scenario("posted split and verified gross have different cents", RECEIPT_MISMATCH, f -> {
                SplitProof p = f.splitProofs.getFirst();
                f.splitProofs.set(0, new SplitProof(p.split(), p.receipt(), p.canonical(),
                        p.tender(), money("80.01"), p.actuallyReceivedAt()));
            }),
            scenario("wallet is not accepted for this first-batch receipt scope", RECEIPT_MISMATCH, f -> {
                Receipt wallet = f.receipt("wallet", 'd', Tender.WALLET, "20.00", AT_MIDNIGHT);
                f.recover("b", f.leg(wallet, "20.00"));
            }),
            scenario("cannot spend a cent more than the original face", GROSS_LIMIT_EXCEEDED,
                    f -> f.recover("b", f.leg(f.receipts.getFirst(), "20.01"))),
            scenario("legacy cash alias is unresolved, not presumed unused for M4", LEGACY_RECEIPT_UNRESOLVED,
                    f -> f.legacy(false)),
            scenario("receipt used by known legacy scope is not M4 capacity", RECEIPT_MISMATCH, f -> {
                f.legacy(true);
                Receipt m4 = f.receipts.getFirst();
                LegacyReceipt existing = f.legacyReceipts.getFirst();
                f.legacyReceipts.set(0, new LegacyReceipt(existing.split(), existing.receipt(), m4.canonical()));
            })
        );
    }

    @Test
    void rejectsMoneyAndTimeThatCannotMatchFrozenFacts() {
        Fixture f = firstRecovery();
        Receipt r = f.receipts.getFirst();
        for (String invalid : List.of("0.00", "-0.01", "0.001", "100000000000000000.00")) {
            assertEquals(INVALID_FACT, assertThrows(Unreconciled.class,
                    () -> new Receipt(r.key(), r.canonical(), money(invalid), BEFORE_MIDNIGHT)).reason());
        }
        assertEquals(INVALID_FACT, assertThrows(Unreconciled.class, () -> new Receipt(r.key(), r.canonical(),
                r.faceGross(), BEFORE_MIDNIGHT.plusNanos(1))).reason());
    }

    private static Arguments scenario(String name, Refusal reason, Consumer<Fixture> mutation) {
        return Arguments.of(name, reason, mutation);
    }

    private static Fixture firstRecovery() {
        Fixture f = new Fixture();
        Receipt cash = f.receipt("receipt-a", 'a', Tender.CASH, "100.00", BEFORE_MIDNIGHT);
        f.recover("a", f.leg(cash, "80.00"));
        return f;
    }

    private static BigDecimal money(String value) { return new BigDecimal(value); }

    private record Leg(Receipt receipt, BigDecimal gross) {}

    private static PostedHead legacyHead(HeadKey key, PaymentKind kind, String amount, Instant at, ReceiptKey receipt) {
        var split = new PostedSplit(new SplitKey(key, "split-" + key.payment()), Tender.CASH, money(amount), receipt);
        return new PostedHead(key, kind, money(amount), at, List.of(split));
    }

    private static class Fixture {
        String store = STORE;
        final List<PostedHead> heads = new ArrayList<>();
        final List<Legacy> legacy = new ArrayList<>();
        final List<LegacyReceipt> legacyReceipts = new ArrayList<>();
        final List<Admission> admissions = new ArrayList<>();
        final List<Recovery> recoveries = new ArrayList<>();
        final List<Receipt> receipts = new ArrayList<>();
        final List<SplitProof> splitProofs = new ArrayList<>();

        Snapshot snapshot() {
            return new Snapshot(store, OBSERVED, heads, legacy, legacyReceipts, admissions, recoveries, receipts, splitProofs);
        }

        Receipt receipt(String id, char fingerprint, Tender tender, String face, Instant at) {
            var r = new Receipt(new ReceiptKey(STORE, id),
                    new CanonicalReceipt(STORE, tender, "source-" + tender, String.valueOf(fingerprint).repeat(64)),
                    money(face), at);
            receipts.add(r);
            return r;
        }

        Leg leg(Receipt receipt, String amount) { return new Leg(receipt, money(amount)); }

        void recover(String label, Leg... legs) {
            var original = new OrderKey(STORE, "expired-" + label);
            var order = new OrderKey(STORE, "recovery-" + label);
            var key = new HeadKey(order, "settlement-" + label, "payment-" + label);
            var released = new ReleasedTimeout(original, EXPIRED_AT, GOODS);
            BigDecimal gross = new BigDecimal("0.00");
            var posted = new ArrayList<PostedSplit>();
            for (int ix = 0; ix < legs.length; ix++) {
                Leg leg = legs[ix];
                Receipt receipt = leg.receipt();
                var split = new SplitKey(key, "split-" + label + "-" + ix);
                posted.add(new PostedSplit(split, receipt.canonical().tender(), leg.gross(), receipt.key()));
                splitProofs.add(new SplitProof(split, receipt.key(), receipt.canonical(),
                        receipt.canonical().tender(), leg.gross(), receipt.actuallyReceivedAt()));
                gross = gross.add(leg.gross());
            }
            var sale = new Sale(original, order, "sold-" + label, SOLD_AT, gross, GOODS);
            var delivery = new Delivery(original, order, "delivered-" + label, DELIVERED_AT, GOODS);
            heads.add(new PostedHead(key, PaymentKind.INITIAL_SETTLEMENT, gross, HEAD_AT, posted));
            recoveries.add(new Recovery(key, original, released, sale, delivery));
            admissions.add(new Admission(key, original, sale.fact(), delivery.fact()));
        }

        void legacy(boolean canonicalKnown) {
            var order = new OrderKey(STORE, "ordinary-order");
            var c1 = new HeadKey(order, "ordinary-settlement", "old-first");
            var c2 = new HeadKey(order, "ordinary-settlement", "old-supplement");
            var cashReceipt = new ReceiptKey(STORE, "legacy-cash-receipt");
            heads.add(legacyHead(c1, PaymentKind.INITIAL_SETTLEMENT, "10.00", BEFORE_MIDNIGHT, null));
            var supplement = legacyHead(c2, PaymentKind.SUPPLEMENT_COLLECTION, "3.00", AT_MIDNIGHT, cashReceipt);
            heads.add(supplement);
            legacy.add(new Legacy(c1, LegacyFamily.C1));
            legacy.add(new Legacy(c2, LegacyFamily.C2));
            if (canonicalKnown) {
                legacyReceipts.add(new LegacyReceipt(supplement.splits().getFirst().key(), cashReceipt,
                        new CanonicalReceipt(STORE, Tender.CASH, "source-CASH", "c".repeat(64))));
            }
        }
    }
}
