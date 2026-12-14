package com.newpet.order;

import static com.newpet.order.OfflineReceiptFacts.*;
import static com.newpet.order.OfflineReceiptFacts.Refusal.*;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;

/**
 * Pure internal attribution and gross-capacity rules. No authorization, source lookup,
 * writes, refunds, inventory, network, feature registration or reporting endpoint.
 */
final class OfflineReceiptAttribution {
    private static final ZoneId BEIJING = ZoneId.of("Asia/Shanghai");
    private static final BigDecimal ZERO = new BigDecimal("0.00");

    private OfflineReceiptAttribution() {}

    record LegacyArrival(HeadKey head, LegacyFamily family, BigDecimal gross, Instant actuallyReceivedAt) {
        LocalDate beijingDay() { return actuallyReceivedAt.atZone(BEIJING).toLocalDate(); }
    }

    record RecoveryArrival(SplitKey split, BigDecimal gross, Instant actuallyReceivedAt) {
        LocalDate beijingDay() { return actuallyReceivedAt.atZone(BEIJING).toLocalDate(); }
    }

    record GrossCapacity(BigDecimal faceGross, BigDecimal allocatedGross, BigDecimal remainingGross) {}

    record Attribution(List<LegacyArrival> legacy, List<RecoveryArrival> recovered,
                       Map<ReceiptKey, GrossCapacity> capacity) {
        Attribution {
            legacy = List.copyOf(legacy);
            recovered = List.copyOf(recovered);
            capacity = Map.copyOf(capacity);
        }
    }

    /**
     * Reconcile one closed set or throw a fact-only refusal. An authoritative resolver must
     * prove the snapshot is complete; the absence of an input row cannot certify a payment
     * as legacy or prove a prior allocation did not exist. This projection is not a write guard.
     */
    static Attribution reconcile(Snapshot snapshot) {
        require(snapshot != null, INVALID_FACT);
        index(snapshot.heads(), head -> head.key().payment()); // one physical posted head
        var legacy = index(snapshot.legacy(), Legacy::head);
        var legacyProofs = index(snapshot.legacyReceipts(), LegacyReceipt::split);
        var admitted = index(snapshot.admissions(), Admission::head);
        var recovered = index(snapshot.recoveries(), Recovery::head);
        index(snapshot.recoveries(), Recovery::recoveredOrderPointsTo);
        index(snapshot.recoveries(), row -> row.head().order());
        index(snapshot.recoveries(), row -> row.sale().fact());
        index(snapshot.recoveries(), row -> row.delivery().fact());
        var receipts = index(snapshot.receipts(), Receipt::key);
        index(snapshot.receipts(), Receipt::canonical);
        var proofs = index(snapshot.splitProofs(), SplitProof::split);
        var splitIds = new HashSet<String>();
        var postedOrders = new HashSet<OrderKey>();
        for (PostedHead head : snapshot.heads()) {
            sameStore(snapshot.store(), head.key().order().store());
            postedOrders.add(head.key().order());
            validatePosted(head, splitIds);
            require(legacy.containsKey(head.key()) != admitted.containsKey(head.key()),
                    INCOMPLETE_OR_AMBIGUOUS_SOURCE);
        }

        var ordinary = new ArrayList<LegacyArrival>();
        var sales = new ArrayList<RecoveryArrival>();
        var usedLegacyReceipts = new HashSet<ReceiptKey>();
        var usedCanonicalLegacy = new HashSet<CanonicalReceipt>();
        var unresolvedLegacy = EnumSet.noneOf(Tender.class);
        for (PostedHead head : snapshot.heads()) {
            Legacy row = legacy.remove(head.key());
            if (row == null) continue;
            require(!recovered.containsKey(head.key()), INCOMPLETE_OR_AMBIGUOUS_SOURCE);
            if (row.family() == LegacyFamily.C1) {
                require(head.kind() == PaymentKind.INITIAL_SETTLEMENT
                        && head.splits().stream().allMatch(split -> split.receipt() == null),
                        INCOMPLETE_OR_AMBIGUOUS_SOURCE);
            } else {
                require(head.kind() == PaymentKind.SUPPLEMENT_COLLECTION && head.splits().size() == 1,
                        INCOMPLETE_OR_AMBIGUOUS_SOURCE);
                PostedSplit split = head.splits().getFirst();
                require(split.tender() == Tender.CASH && split.receipt() != null
                        && usedLegacyReceipts.add(split.receipt()), INCOMPLETE_OR_AMBIGUOUS_SOURCE);
                LegacyReceipt prior = legacyProofs.remove(split.key());
                if (prior == null) {
                    // Keep known C2 ordinary. Unresolved same-channel receipt overlap cannot
                    // establish eligibility of ANY included M4 anchor on that channel.
                    unresolvedLegacy.add(split.tender());
                } else {
                    require(prior.receipt().equals(split.receipt()), RECEIPT_MISMATCH);
                    sameStore(snapshot.store(), prior.canonical().store());
                    require(prior.canonical().tender() == split.tender()
                            && usedCanonicalLegacy.add(prior.canonical()), RECEIPT_MISMATCH);
                }
            }
            require(!head.headOccurredAt().isAfter(snapshot.observedAt()), INVALID_FACT);
            ordinary.add(new LegacyArrival(head.key(), row.family(), head.gross(), head.headOccurredAt()));
        }
        require(legacy.isEmpty() && legacyProofs.isEmpty(), INCOMPLETE_OR_AMBIGUOUS_SOURCE);

        for (Receipt receipt : snapshot.receipts()) {
            sameStore(snapshot.store(), receipt.key().store());
            sameStore(snapshot.store(), receipt.canonical().store());
            require(receipt.canonical().tender().firstBatchExternal()
                    && !receipt.actuallyReceivedAt().isAfter(snapshot.observedAt()), RECEIPT_MISMATCH);
            require(!usedLegacyReceipts.contains(receipt.key())
                    && !usedCanonicalLegacy.contains(receipt.canonical()), RECEIPT_MISMATCH);
            require(!unresolvedLegacy.contains(receipt.canonical().tender()), LEGACY_RECEIPT_UNRESOLVED);
        }

        var used = new HashMap<ReceiptKey, BigDecimal>();
        for (PostedHead head : snapshot.heads()) {
            Admission admission = admitted.remove(head.key());
            if (admission == null) continue;
            Recovery recovery = recovered.remove(head.key());
            require(recovery != null && head.kind() == PaymentKind.INITIAL_SETTLEMENT,
                    INCOMPLETE_OR_AMBIGUOUS_SOURCE);
            proveRecovery(head, admission, recovery, postedOrders, snapshot.observedAt());
            for (PostedSplit split : head.splits()) {
                SplitProof proof = proofs.remove(split.key());
                require(proof != null && split.receipt() != null && split.tender().firstBatchExternal(),
                        RECEIPT_MISMATCH);
                Receipt receipt = receipts.get(split.receipt());
                require(receipt != null && split.receipt().equals(proof.receipt())
                        && split.tender() == proof.tender() && split.tender() == receipt.canonical().tender()
                        && split.gross().equals(proof.gross())
                        && receipt.canonical().equals(proof.canonical())
                        && receipt.actuallyReceivedAt().equals(proof.actuallyReceivedAt()), RECEIPT_MISMATCH);

                BigDecimal allocated = used.merge(receipt.key(), split.gross(), BigDecimal::add);
                // Allocation uses immutable posted gross, never net collections or a refund balance.
                require(allocated.compareTo(receipt.faceGross()) <= 0, GROSS_LIMIT_EXCEEDED);
                sales.add(new RecoveryArrival(split.key(), split.gross(), proof.actuallyReceivedAt()));
            }
        }
        require(admitted.isEmpty() && recovered.isEmpty() && proofs.isEmpty(), INCOMPLETE_OR_AMBIGUOUS_SOURCE);

        var capacity = new HashMap<ReceiptKey, GrossCapacity>();
        receipts.forEach((key, receipt) -> {
            BigDecimal allocated = used.getOrDefault(key, ZERO);
            capacity.put(key, new GrossCapacity(receipt.faceGross(), allocated, receipt.faceGross().subtract(allocated)));
        });
        return new Attribution(ordinary, sales, capacity);
    }

    private static void validatePosted(PostedHead head, Set<String> splitIds) {
        require(!head.splits().isEmpty() && head.splits().size() <= 2, INVALID_FACT);
        BigDecimal total = ZERO;
        var tenders = EnumSet.noneOf(Tender.class);
        for (PostedSplit split : head.splits()) {
            require(split.key().head().equals(head.key()) && splitIds.add(split.key().split())
                    && tenders.add(split.tender()), INCOMPLETE_OR_AMBIGUOUS_SOURCE);
            if (split.receipt() != null) sameStore(head.key().order().store(), split.receipt().store());
            total = total.add(split.gross());
        }
        require(total.equals(head.gross()), INVALID_FACT);
    }

    private static void proveRecovery(PostedHead head, Admission admission, Recovery proof,
                                      Set<OrderKey> postedOrders, Instant observedAt) {
        OrderKey original = admission.original();
        OrderKey newOrder = head.key().order();
        sameStore(newOrder.store(), original.store());
        require(!postedOrders.contains(original) && original.equals(proof.recoveredOrderPointsTo())
                && original.equals(proof.timeout().original()) && original.equals(proof.sale().original())
                && original.equals(proof.delivery().original()) && newOrder.equals(proof.sale().recovered())
                && newOrder.equals(proof.delivery().recovered()) && admission.saleFact().equals(proof.sale().fact())
                && admission.deliveryFact().equals(proof.delivery().fact())
                && head.gross().equals(proof.sale().gross()), EXPIRED_SALE_MISMATCH);
        require(!proof.timeout().expiredAt().isAfter(observedAt) && !proof.sale().soldAt().isAfter(observedAt)
                && !proof.delivery().deliveredAt().isAfter(observedAt), EXPIRED_SALE_MISMATCH);
        var released = index(proof.timeout().releasedGoods(), Goods::originalLine);
        require(!released.isEmpty() && released.equals(index(proof.sale().goods(), Goods::originalLine))
                && released.equals(index(proof.delivery().goods(), Goods::originalLine)), EXPIRED_SALE_MISMATCH);
    }

    private static void sameStore(String expected, String candidate) {
        require(expected.equals(candidate), SCOPE_MISMATCH);
    }

    private static <K, V> Map<K, V> index(List<V> entries, Function<V, K> key) {
        var indexed = new HashMap<K, V>();
        for (V value : entries) {
            require(indexed.putIfAbsent(key.apply(value), value) == null, INCOMPLETE_OR_AMBIGUOUS_SOURCE);
        }
        return indexed;
    }
}
