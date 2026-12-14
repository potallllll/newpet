package com.newpet.coupon;

import static com.newpet.coupon.OrdinaryInviteDeadlines.OrdinaryCiphertextLink.OTHER_OR_UNPROVEN;
import static com.newpet.coupon.OrdinaryInviteDeadlines.OrdinaryCiphertextLink.VERIFIED_ORDINARY_CODE_ENVELOPE;
import static com.newpet.coupon.OrdinaryInviteDeadlines.RetentionReview.*;
import static org.junit.jupiter.api.Assertions.*;

import com.newpet.coupon.OrdinaryInviteDeadlines.OrdinaryCiphertext;
import com.newpet.coupon.OrdinaryInviteDeadlines.SessionHistory;
import java.time.Duration;
import java.time.Instant;
import org.junit.jupiter.api.Test;

class OrdinaryInviteDeadlinesTest {
    private static final Instant ISSUED = Instant.parse("2027-01-30T16:00:00.123Z");
    private static final Instant HARD = ISSUED.plus(Duration.ofHours(12));
    private static final Instant SESSION_CUTOFF = HARD.plus(Duration.ofDays(7));
    private static final Instant CODE_CUTOFF = ISSUED.plus(Duration.ofHours(72));
    private static final SessionHistory SESSION = new SessionHistory(ISSUED, HARD);
    private static final OrdinaryCiphertext CIPHER = new OrdinaryCiphertext(
            VERIFIED_ORDINARY_CODE_ENVELOPE, ISSUED, CODE_CUTOFF, CODE_CUTOFF);

    @Test
    void sessionHistoryUsesStrictlyMoreThanSevenDaysAfterOriginalHardExpiry() {
        assertEquals(KEEP, OrdinaryInviteDeadlines.reviewSessionHistory(SESSION, HARD));
        assertEquals(KEEP, OrdinaryInviteDeadlines.reviewSessionHistory(SESSION, SESSION_CUTOFF.minusMillis(1)));
        assertEquals(KEEP, OrdinaryInviteDeadlines.reviewSessionHistory(SESSION, SESSION_CUTOFF));
        assertEquals(DUE_FOR_DRY_RUN_REVIEW,
                OrdinaryInviteDeadlines.reviewSessionHistory(SESSION, SESSION_CUTOFF.plusMillis(1)));
    }

    @Test
    void ordinaryCiphertextIsIndependentlyDueAtItsOwnReplayCutoff() {
        assertEquals(KEEP, OrdinaryInviteDeadlines.reviewOrdinaryCiphertext(CIPHER, CODE_CUTOFF.minusMillis(1)));
        assertEquals(DUE_FOR_DRY_RUN_REVIEW, OrdinaryInviteDeadlines.reviewOrdinaryCiphertext(CIPHER, CODE_CUTOFF));
        assertEquals(DUE_FOR_DRY_RUN_REVIEW,
                OrdinaryInviteDeadlines.reviewOrdinaryCiphertext(CIPHER, CODE_CUTOFF.plusMillis(1)));
        assertEquals(KEEP, OrdinaryInviteDeadlines.reviewSessionHistory(SESSION, CODE_CUTOFF));
    }

    @Test
    void sessionRetirementDoesNotMakeAFreshDifferentCodeDue() {
        Instant observation = SESSION_CUTOFF.plusMillis(1);
        Instant recent = observation.minus(Duration.ofHours(4));
        Instant laterCutoff = recent.plus(Duration.ofHours(72));
        var recentCipher = new OrdinaryCiphertext(VERIFIED_ORDINARY_CODE_ENVELOPE, recent, laterCutoff, laterCutoff);
        assertEquals(DUE_FOR_DRY_RUN_REVIEW, OrdinaryInviteDeadlines.reviewSessionHistory(SESSION, observation));
        assertEquals(KEEP, OrdinaryInviteDeadlines.reviewOrdinaryCiphertext(recentCipher, observation));
    }

    @Test
    void unrelatedTruncatedOrExtendedCiphertextIsNeverPromotedByItsAge() {
        for (var incorrect : new OrdinaryCiphertext[] {
                new OrdinaryCiphertext(OTHER_OR_UNPROVEN, ISSUED, CODE_CUTOFF, CODE_CUTOFF),
                new OrdinaryCiphertext(null, ISSUED, CODE_CUTOFF, CODE_CUTOFF),
                new OrdinaryCiphertext(VERIFIED_ORDINARY_CODE_ENVELOPE, ISSUED, CODE_CUTOFF, CODE_CUTOFF.minusMillis(1)),
                new OrdinaryCiphertext(VERIFIED_ORDINARY_CODE_ENVELOPE, ISSUED, CODE_CUTOFF, CODE_CUTOFF.plusMillis(1)),
                new OrdinaryCiphertext(VERIFIED_ORDINARY_CODE_ENVELOPE, ISSUED, HARD, HARD),
                new OrdinaryCiphertext(VERIFIED_ORDINARY_CODE_ENVELOPE, ISSUED, SESSION_CUTOFF, SESSION_CUTOFF),
                new OrdinaryCiphertext(VERIFIED_ORDINARY_CODE_ENVELOPE, ISSUED, CODE_CUTOFF, null),
                new OrdinaryCiphertext(VERIFIED_ORDINARY_CODE_ENVELOPE, ISSUED, null, CODE_CUTOFF)
        }) {
            assertEquals(HOLD_UNVERIFIED,
                    OrdinaryInviteDeadlines.reviewOrdinaryCiphertext(incorrect, SESSION_CUTOFF.plusMillis(1)),
                    () -> incorrect.toString());
        }
    }

    @Test
    void anIdleDeadlineOrReplacementHardDeadlineDoesNotReplaceTheOriginalTwelveHours() {
        for (Instant wrong : new Instant[] {null, ISSUED, HARD.minusMillis(1), HARD.plusMillis(1),
                ISSUED.plus(Duration.ofHours(2)), CODE_CUTOFF}) {
            assertEquals(HOLD_UNVERIFIED, OrdinaryInviteDeadlines.reviewSessionHistory(
                    new SessionHistory(ISSUED, wrong), SESSION_CUTOFF.plusMillis(1)));
        }
    }

    @Test
    void absentFutureOrUnknownObservationCannotDeclareAnythingDue() {
        assertEquals(HOLD_UNVERIFIED, OrdinaryInviteDeadlines.reviewSessionHistory(null, SESSION_CUTOFF.plusMillis(1)));
        assertEquals(HOLD_UNVERIFIED, OrdinaryInviteDeadlines.reviewOrdinaryCiphertext(null, CODE_CUTOFF));
        for (Instant moment : new Instant[] {null, ISSUED.minusMillis(1)}) {
            assertEquals(HOLD_UNVERIFIED, OrdinaryInviteDeadlines.reviewSessionHistory(SESSION, moment));
            assertEquals(HOLD_UNVERIFIED, OrdinaryInviteDeadlines.reviewOrdinaryCiphertext(CIPHER, moment));
        }
        assertEquals(HOLD_UNVERIFIED, OrdinaryInviteDeadlines.reviewSessionHistory(
                new SessionHistory(null, HARD), SESSION_CUTOFF.plusMillis(1)));
        assertEquals(HOLD_UNVERIFIED, OrdinaryInviteDeadlines.reviewOrdinaryCiphertext(
                new OrdinaryCiphertext(VERIFIED_ORDINARY_CODE_ENVELOPE, null, CODE_CUTOFF, CODE_CUTOFF), CODE_CUTOFF));
    }

    @Test
    void elapsedComparisonCannotOverflowNearInstantMaximum() {
        Instant hard = Instant.MAX.minus(Duration.ofDays(1));
        Instant issued = hard.minus(Duration.ofHours(12));
        assertEquals(KEEP, OrdinaryInviteDeadlines.reviewSessionHistory(new SessionHistory(issued, hard), Instant.MAX));
        assertEquals(HOLD_UNVERIFIED,
                OrdinaryInviteDeadlines.reviewSessionHistory(new SessionHistory(Instant.MIN, Instant.MAX), Instant.MAX));
        assertEquals(DUE_FOR_DRY_RUN_REVIEW, OrdinaryInviteDeadlines.reviewOrdinaryCiphertext(
                new OrdinaryCiphertext(VERIFIED_ORDINARY_CODE_ENVELOPE, Instant.MAX.minus(Duration.ofHours(72)),
                        Instant.MAX, Instant.MAX),
                Instant.MAX));
    }
}
