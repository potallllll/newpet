package com.newpet.coupon;

import static com.newpet.coupon.OrdinaryInviteRecoveryPolicy.ClaimFact.*;
import static com.newpet.coupon.OrdinaryInviteRecoveryPolicy.Decision.*;
import static com.newpet.coupon.OrdinaryInviteRecoveryPolicy.Proof.NO_MATCH;
import static com.newpet.coupon.OrdinaryInviteRecoveryPolicy.Proof.VERIFIED;
import static org.junit.jupiter.api.Assertions.*;

import com.newpet.coupon.OrdinaryInviteRecoveryPolicy.ClaimFact;
import com.newpet.coupon.OrdinaryInviteRecoveryPolicy.Decision;
import com.newpet.coupon.OrdinaryInviteRecoveryPolicy.IssueEvidence;
import com.newpet.coupon.OrdinaryInviteRecoveryPolicy.IssuerScope;
import com.newpet.coupon.OrdinaryInviteRecoveryPolicy.Proof;
import com.newpet.coupon.OrdinaryInviteRecoveryPolicy.RedeemerScope;
import com.newpet.coupon.OrdinaryInviteRecoveryPolicy.RedemptionEvidence;
import java.time.Duration;
import java.time.Instant;
import java.util.Arrays;
import java.util.List;
import org.junit.jupiter.api.Test;

class OrdinaryInviteRecoveryPolicyTest {
    private static final Instant ISSUED = Instant.parse("2027-01-30T16:00:00.123Z");
    private static final Instant END = ISSUED.plus(Duration.ofHours(72));
    private static final Proof[] CHECKS = {null, Proof.UNKNOWN, NO_MATCH, VERIFIED};
    private static final IssuerScope ISSUER = new IssuerScope(VERIFIED, VERIFIED, VERIFIED);
    private static final RedeemerScope REDEEMER = new RedeemerScope(VERIFIED, VERIFIED, VERIFIED);

    private static Decision issue(IssuerScope scope, Proof snapshot, Instant observed, ClaimFact claim, Proof cipher) {
        return OrdinaryInviteRecoveryPolicy.reviewIssue(
                new IssueEvidence(scope, snapshot, ISSUED, END, observed, claim, cipher));
    }

    @Test
    void onlyTheVerifiedOriginalIssueCanBeReadBeforeTheSignedCutoff() {
        assertEquals(READ_ORIGINAL_ISSUE_ONLY, issue(ISSUER, VERIFIED, ISSUED, VERIFIED_UNCLAIMED, VERIFIED));
        assertEquals(READ_ORIGINAL_ISSUE_ONLY, issue(ISSUER, VERIFIED, END.minusMillis(1), VERIFIED_UNCLAIMED, VERIFIED));
    }

    @Test
    void verifiedOwnerConflictRemainsProtectedAtAndAfterCutoffEvenWithoutCiphertext() {
        for (ClaimFact claim : new ClaimFact[] {null, UNKNOWN, VERIFIED_UNCLAIMED, VERIFIED_CLAIMED}) {
            for (Proof secret : CHECKS) {
                assertEquals(HOLD_PROTECTED_ISSUE_CONFLICT, issue(ISSUER, VERIFIED, END, claim, secret));
                assertEquals(HOLD_PROTECTED_ISSUE_CONFLICT, issue(ISSUER, VERIFIED, END.plusMillis(1), claim, secret));
            }
        }
    }

    @Test
    void verifiedPriorClaimNeverRevealsOriginalCodeEvenBeforeTheCutoff() {
        for (Proof secret : CHECKS) {
            assertEquals(HOLD_PROTECTED_ISSUE_CONFLICT,
                    issue(ISSUER, VERIFIED, END.minusMillis(1), VERIFIED_CLAIMED, secret));
        }
    }

    @Test
    void unresolvedPriorClaimOrOriginalCiphertextNeverReturnsOriginalIssue() {
        for (Proof secret : CHECKS) {
            assertEquals(HOLD_UNVERIFIED, issue(ISSUER, VERIFIED, END.minusMillis(1), UNKNOWN, secret));
            assertEquals(HOLD_UNVERIFIED, issue(ISSUER, VERIFIED, END.minusMillis(1), null, secret));
        }
        for (Proof secret : new Proof[] {null, Proof.UNKNOWN, NO_MATCH}) {
            assertEquals(HOLD_UNVERIFIED, issue(ISSUER, VERIFIED, END.minusMillis(1), VERIFIED_UNCLAIMED, secret));
        }
    }

    @Test
    void evenAnApparentlyClaimedCodeDoesNotEstablishConflictWithoutValidSignedTimeAndProof() {
        for (Proof snapshot : new Proof[] {null, Proof.UNKNOWN, NO_MATCH}) {
            assertEquals(HOLD_UNVERIFIED, issue(ISSUER, snapshot, END.plusMillis(1), VERIFIED_CLAIMED, VERIFIED));
        }
        for (Instant expiry : new Instant[] {null, ISSUED, END.minusMillis(1), END.plusMillis(1)}) {
            assertEquals(HOLD_UNVERIFIED, OrdinaryInviteRecoveryPolicy.reviewIssue(
                    new IssueEvidence(ISSUER, VERIFIED, ISSUED, expiry, END.plusMillis(1), VERIFIED_CLAIMED, VERIFIED)));
        }
        assertEquals(HOLD_UNVERIFIED, issue(ISSUER, VERIFIED, ISSUED.minusMillis(1), VERIFIED_CLAIMED, VERIFIED));
        assertEquals(HOLD_UNVERIFIED, issue(ISSUER, VERIFIED, null, VERIFIED_CLAIMED, VERIFIED));
        assertEquals(HOLD_UNVERIFIED, OrdinaryInviteRecoveryPolicy.reviewIssue(
                new IssueEvidence(ISSUER, VERIFIED, null, END, END.plusMillis(1), VERIFIED_CLAIMED, VERIFIED)));
    }

    @Test
    void issuanceScopeAndOriginalRequestGateAllRecoveryAndEvenKnowledgeOfConflict() {
        int cases = 0;
        for (Proof currentOwner : CHECKS) {
            for (Proof originalActorLineage : CHECKS) {
                for (Proof exactOriginalAction : CHECKS) {
                    var scope = new IssuerScope(currentOwner, originalActorLineage, exactOriginalAction);
                    var guard = Arrays.asList(currentOwner, originalActorLineage, exactOriginalAction);
                    var actual = List.of(
                            issue(scope, VERIFIED, END.minusMillis(1), VERIFIED_UNCLAIMED, VERIFIED),
                            issue(scope, VERIFIED, END, VERIFIED_UNCLAIMED, VERIFIED),
                            issue(scope, VERIFIED, END.minusMillis(1), VERIFIED_CLAIMED, VERIFIED));
                    List<Decision> expected = guard.stream().allMatch(VERIFIED::equals)
                            ? List.of(READ_ORIGINAL_ISSUE_ONLY, HOLD_PROTECTED_ISSUE_CONFLICT, HOLD_PROTECTED_ISSUE_CONFLICT)
                            : guard.contains(NO_MATCH) ? List.of(NO_VISIBLE_MATCH, NO_VISIBLE_MATCH, NO_VISIBLE_MATCH)
                            : List.of(HOLD_UNVERIFIED, HOLD_UNVERIFIED, HOLD_UNVERIFIED);
                    assertEquals(expected, actual, scope::toString);
                    cases += actual.size();
                }
            }
        }
        assertEquals(192, cases);
    }

    @Test
    void currentRoleAloneDoesNotRecoverAPreviousOwnersIssueOrRecoverMissingHistory() {
        // A different owner with the same job role has no historical platform-account lineage.
        assertEquals(NO_VISIBLE_MATCH, issue(new IssuerScope(VERIFIED, NO_MATCH, VERIFIED), VERIFIED,
                END.minusMillis(1), VERIFIED_UNCLAIMED, VERIFIED));
        // An original owner on a new session can still be missing the original history.
        assertEquals(HOLD_UNVERIFIED, issue(new IssuerScope(VERIFIED, Proof.UNKNOWN, VERIFIED), VERIFIED,
                END.plusMillis(1), VERIFIED_CLAIMED, VERIFIED));
    }

    @Test
    void allFourAuthoritativeFactsAreRequiredToReadTheExistingCustomerCoupon() {
        int cases = 0;
        for (Proof currentBinding : CHECKS) {
            for (Proof originalActor : CHECKS) {
                for (Proof exactOriginalAction : CHECKS) {
                    for (Proof exactOriginalInstance : CHECKS) {
                        var scope = new RedeemerScope(currentBinding, originalActor, exactOriginalAction);
                        var evidence = new RedemptionEvidence(scope, exactOriginalInstance);
                        var guards = Arrays.asList(currentBinding, originalActor, exactOriginalAction);
                        Decision expected = guards.contains(NO_MATCH) ? NO_VISIBLE_MATCH
                                : guards.stream().allMatch(VERIFIED::equals) && exactOriginalInstance == VERIFIED
                                ? READ_ORIGINAL_REDEMPTION_ONLY : HOLD_UNVERIFIED;
                        assertEquals(expected, OrdinaryInviteRecoveryPolicy.reviewRedemption(evidence), evidence::toString);
                        cases++;
                    }
                }
            }
        }
        assertEquals(256, cases);
    }

    @Test
    void customerClaimRecoveryDoesNotDependOnOriginalCodeExpiryOrSecretAvailability() {
        assertEquals(READ_ORIGINAL_REDEMPTION_ONLY,
                OrdinaryInviteRecoveryPolicy.reviewRedemption(new RedemptionEvidence(REDEEMER, VERIFIED)));
        assertEquals(HOLD_UNVERIFIED,
                OrdinaryInviteRecoveryPolicy.reviewRedemption(new RedemptionEvidence(REDEEMER, Proof.UNKNOWN)));
        // A customer authenticated at another store is not thereby permitted to retrieve this instance.
        assertEquals(NO_VISIBLE_MATCH, OrdinaryInviteRecoveryPolicy.reviewRedemption(
                new RedemptionEvidence(new RedeemerScope(NO_MATCH, VERIFIED, VERIFIED), VERIFIED)));
    }

    @Test
    void nullInputsNeverMakeACodeOrCouponVisible() {
        assertEquals(HOLD_UNVERIFIED, OrdinaryInviteRecoveryPolicy.reviewIssue(null));
        assertEquals(HOLD_UNVERIFIED, issue(null, VERIFIED, END, VERIFIED_CLAIMED, VERIFIED));
        assertEquals(HOLD_UNVERIFIED, OrdinaryInviteRecoveryPolicy.reviewRedemption(null));
        assertEquals(HOLD_UNVERIFIED,
                OrdinaryInviteRecoveryPolicy.reviewRedemption(new RedemptionEvidence(null, VERIFIED)));
    }
}
