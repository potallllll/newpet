package com.newpet.order;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Objects;
import java.util.regex.Pattern;

/**
 * Internal value types for independently verified, same-snapshot receipt facts.
 * Not request DTOs, database projections, proof issuers or persistence contracts.
 */
final class OfflineReceiptFacts {
    private static final Pattern FINGERPRINT = Pattern.compile("[0-9a-f]{64}");
    private static final Instant MIN_DATETIME = Instant.parse("1000-01-01T00:00:00Z");
    private static final Instant MAX_DATETIME = Instant.parse("9999-12-31T23:59:59.999Z");

    private OfflineReceiptFacts() {}

    enum Refusal {
        INVALID_FACT, SCOPE_MISMATCH, INCOMPLETE_OR_AMBIGUOUS_SOURCE, EXPIRED_SALE_MISMATCH,
        RECEIPT_MISMATCH, LEGACY_RECEIPT_UNRESOLVED, GROSS_LIMIT_EXCEEDED
    }

    /** Internal only: does not include source IDs, references, amounts or other fact contents. */
    static final class Unreconciled extends RuntimeException {
        private final Refusal reason;

        Unreconciled(Refusal reason) {
            super(reason.name());
            this.reason = reason;
        }

        Refusal reason() { return reason; }
    }

    enum Tender {
        WECHAT, ALIPAY, CASH, WALLET, OTHER;

        boolean firstBatchExternal() {
            return this == WECHAT || this == ALIPAY || this == CASH;
        }
    }

    enum PaymentKind { INITIAL_SETTLEMENT, SUPPLEMENT_COLLECTION }
    enum LegacyFamily { C1, C2 }

    record OrderKey(String store, String order) {
        OrderKey { opaque(store); opaque(order); }
    }

    record HeadKey(OrderKey order, String settlement, String payment) {
        HeadKey { present(order); opaque(settlement); opaque(payment); }
    }

    record SplitKey(HeadKey head, String split) {
        SplitKey { present(head); opaque(split); }
    }

    record ReceiptKey(String store, String receipt) {
        ReceiptKey { opaque(store); opaque(receipt); }
    }

    /** Approved opaque namespace and fingerprint; no raw reference, account number or image. */
    record CanonicalReceipt(String store, Tender tender, String namespace, String fingerprint) {
        CanonicalReceipt {
            opaque(store);
            present(tender);
            opaque(namespace);
            require(fingerprint != null && FINGERPRINT.matcher(fingerprint).matches(), Refusal.INVALID_FACT);
        }
    }

    record PostedHead(HeadKey key, PaymentKind kind, BigDecimal gross, Instant headOccurredAt,
                      List<PostedSplit> splits) {
        PostedHead {
            present(key);
            present(kind);
            gross = positiveMoney(gross);
            millis(headOccurredAt);
            splits = immutable(splits);
        }
    }

    record PostedSplit(SplitKey key, Tender tender, BigDecimal gross, ReceiptKey receipt) {
        PostedSplit {
            present(key);
            present(tender);
            gross = positiveMoney(gross);
        }
    }

    /** Positive ordinary admission by the existing reader, not inferred by absence of M4 data. */
    record Legacy(HeadKey head, LegacyFamily family) {
        Legacy { present(head); present(family); }
    }

    /** An independently resolved canonical identity for a known legacy split's receipt. */
    record LegacyReceipt(SplitKey split, ReceiptKey receipt, CanonicalReceipt canonical) {
        LegacyReceipt { present(split); present(receipt); present(canonical); }
    }

    /** Independent, first-batch M4 admission. Never created from a payment kind or external ID. */
    record Admission(HeadKey head, OrderKey original, String saleFact, String deliveryFact) {
        Admission { present(head); present(original); opaque(saleFact); opaque(deliveryFact); }
    }

    /** The existing released line identity, SKU and quantity, not a new financial unit. */
    record Goods(String originalLine, String sku, int quantity) {
        Goods {
            opaque(originalLine);
            opaque(sku);
            require(quantity > 0, Refusal.INVALID_FACT);
        }
    }

    /** Construct only after verifying timeout closure and the prior reservation release. */
    record ReleasedTimeout(OrderKey original, Instant expiredAt, List<Goods> releasedGoods) {
        ReleasedTimeout {
            present(original);
            millis(expiredAt);
            releasedGoods = immutable(releasedGoods);
        }
    }

    record Sale(OrderKey original, OrderKey recovered, String fact, Instant soldAt, BigDecimal gross,
                List<Goods> goods) {
        Sale {
            present(original);
            present(recovered);
            opaque(fact);
            millis(soldAt);
            gross = positiveMoney(gross);
            goods = immutable(goods);
        }
    }

    record Delivery(OrderKey original, OrderKey recovered, String fact, Instant deliveredAt, List<Goods> goods) {
        Delivery {
            present(original);
            present(recovered);
            opaque(fact);
            millis(deliveredAt);
            goods = immutable(goods);
        }
    }

    /** recoveredOrderPointsTo is read from the recovered order, independently of admission. */
    record Recovery(HeadKey head, OrderKey recoveredOrderPointsTo, ReleasedTimeout timeout, Sale sale,
                    Delivery delivery) {
        Recovery {
            present(head);
            present(recoveredOrderPointsTo);
            present(timeout);
            present(sale);
            present(delivery);
        }
    }

    /** Verified, manually collected original external receipt; the actual occurrence is immutable. */
    record Receipt(ReceiptKey key, CanonicalReceipt canonical, BigDecimal faceGross, Instant actuallyReceivedAt) {
        Receipt {
            present(key);
            present(canonical);
            faceGross = positiveMoney(faceGross);
            millis(actuallyReceivedAt);
        }
    }

    /** Authoritative receipt-side binding for one posted split; not derived from that posted split. */
    record SplitProof(SplitKey split, ReceiptKey receipt, CanonicalReceipt canonical, Tender tender,
                      BigDecimal gross, Instant actuallyReceivedAt) {
        SplitProof {
            present(split);
            present(receipt);
            present(canonical);
            present(tender);
            gross = positiveMoney(gross);
            millis(actuallyReceivedAt);
        }
    }

    /**
     * Complete closed proof set for one store at a consistent snapshot. In particular, the
     * upstream resolver must include all posted gross splits that spend included receipts and
     * their legacy overlap universe. No date/staff prefilter, refund credit or caller-supplied facts.
     */
    record Snapshot(String store, Instant observedAt, List<PostedHead> heads, List<Legacy> legacy,
                    List<LegacyReceipt> legacyReceipts, List<Admission> admissions, List<Recovery> recoveries,
                    List<Receipt> receipts, List<SplitProof> splitProofs) {
        Snapshot {
            opaque(store);
            millis(observedAt);
            heads = immutable(heads);
            legacy = immutable(legacy);
            legacyReceipts = immutable(legacyReceipts);
            admissions = immutable(admissions);
            recoveries = immutable(recoveries);
            receipts = immutable(receipts);
            splitProofs = immutable(splitProofs);
        }
    }

    static void require(boolean ok, Refusal reason) {
        if (!ok) throw new Unreconciled(reason);
    }

    private static void opaque(String value) {
        require(value != null && !value.isBlank() && value.equals(value.strip()), Refusal.INVALID_FACT);
    }

    private static void present(Object value) {
        require(value != null, Refusal.INVALID_FACT);
    }

    private static <T> List<T> immutable(List<T> values) {
        present(values);
        require(values.stream().noneMatch(Objects::isNull), Refusal.INVALID_FACT);
        return List.copyOf(values);
    }

    private static Instant millis(Instant value) {
        present(value);
        require(!value.isBefore(MIN_DATETIME) && !value.isAfter(MAX_DATETIME)
                && value.equals(value.truncatedTo(ChronoUnit.MILLIS)), Refusal.INVALID_FACT);
        return value;
    }

    private static BigDecimal positiveMoney(BigDecimal value) {
        present(value);
        require(value.signum() > 0 && value.scale() >= 0 && value.scale() <= 2, Refusal.INVALID_FACT);
        // Reject precision outside DECIMAL(19,2) before increasing scale.
        require((long) value.precision() - value.scale() <= 17, Refusal.INVALID_FACT);
        return value.setScale(2, RoundingMode.UNNECESSARY);
    }
}
