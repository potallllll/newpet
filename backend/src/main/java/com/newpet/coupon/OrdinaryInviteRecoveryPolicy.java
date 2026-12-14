package com.newpet.coupon;

import java.time.Instant;

/**
 * Pure decision table for original ordinary-invite receipts. No handler, grant, retry,
 * or database action. Inputs must be facts from the same authoritative read, never
 * request-provided assertions. A current session alone does not prove past authorship.
 */
final class OrdinaryInviteRecoveryPolicy {
    enum Proof {
        VERIFIED,
        NO_MATCH,
        UNKNOWN
    }

    enum ClaimFact {
        VERIFIED_UNCLAIMED,
        VERIFIED_CLAIMED,
        UNKNOWN
    }

    enum Decision {
        NO_VISIBLE_MATCH,
        HOLD_UNVERIFIED,
        HOLD_PROTECTED_ISSUE_CONFLICT,
        READ_ORIGINAL_ISSUE_ONLY,
        READ_ORIGINAL_REDEMPTION_ONLY
    }

    record IssuerScope(Proof currentOwnerInIssuingStore, Proof originalStaffAndPlatformAccountLineage,
                       Proof exactCompletedRequestAndInput) {}

    record IssueEvidence(IssuerScope scope, Proof signedOriginalSnapshotBoundToReceipt,
                         Instant originalIssuedAt, Instant originalCodeExpiresAt, Instant serverObservedAt,
                         ClaimFact claimFact, Proof originalCiphertextBoundAndVerified) {}

    record RedeemerScope(Proof currentBoundCustomerInIssuingStore, Proof originalPlatformActorAndCustomer,
                         Proof exactCompletedRequestAndInput) {}

    record RedemptionEvidence(RedeemerScope scope, Proof exactOriginalCouponProjection) {}

    private OrdinaryInviteRecoveryPolicy() {}

    static Decision reviewIssue(IssueEvidence evidence) {
        if (evidence == null || evidence.scope() == null) {
            return Decision.HOLD_UNVERIFIED;
        }
        IssuerScope s = evidence.scope();
        Proof bound = all(s.currentOwnerInIssuingStore(), s.originalStaffAndPlatformAccountLineage(),
                s.exactCompletedRequestAndInput());
        if (bound == Proof.NO_MATCH) {
            return Decision.NO_VISIBLE_MATCH;
        }
        if (bound != Proof.VERIFIED || evidence.signedOriginalSnapshotBoundToReceipt() != Proof.VERIFIED
                || !OrdinaryInviteDeadlines.hasCanonicalCodeWindow(
                        evidence.originalIssuedAt(), evidence.originalCodeExpiresAt())
                || !OrdinaryInviteDeadlines.issuedBy(evidence.originalIssuedAt(), evidence.serverObservedAt())) {
            return Decision.HOLD_UNVERIFIED;
        }
        // Only the already-proven original owner can learn a verified conflict. This decision
        // keeps the local pending marker: it is neither proof of a successful recovery nor reissue.
        if (!evidence.serverObservedAt().isBefore(evidence.originalCodeExpiresAt())
                || evidence.claimFact() == ClaimFact.VERIFIED_CLAIMED) {
            return Decision.HOLD_PROTECTED_ISSUE_CONFLICT;
        }
        if (evidence.claimFact() != ClaimFact.VERIFIED_UNCLAIMED
                || evidence.originalCiphertextBoundAndVerified() != Proof.VERIFIED) {
            return Decision.HOLD_UNVERIFIED;
        }
        return Decision.READ_ORIGINAL_ISSUE_ONLY;
    }

    static Decision reviewRedemption(RedemptionEvidence evidence) {
        if (evidence == null || evidence.scope() == null) {
            return Decision.HOLD_UNVERIFIED;
        }
        RedeemerScope s = evidence.scope();
        Proof bound = all(s.currentBoundCustomerInIssuingStore(), s.originalPlatformActorAndCustomer(),
                s.exactCompletedRequestAndInput());
        if (bound == Proof.NO_MATCH) {
            return Decision.NO_VISIBLE_MATCH;
        }
        // The existing voucher projection must prove the original coupon and its source.
        // The issuing code's deadline and sealed secret do not govern its current status.
        return bound == Proof.VERIFIED && evidence.exactOriginalCouponProjection() == Proof.VERIFIED
                ? Decision.READ_ORIGINAL_REDEMPTION_ONLY : Decision.HOLD_UNVERIFIED;
    }

    private static Proof all(Proof first, Proof second, Proof third) {
        if (first == Proof.NO_MATCH || second == Proof.NO_MATCH || third == Proof.NO_MATCH) {
            return Proof.NO_MATCH;
        }
        return first == Proof.VERIFIED && second == Proof.VERIFIED && third == Proof.VERIFIED
                ? Proof.VERIFIED : Proof.UNKNOWN;
    }
}
