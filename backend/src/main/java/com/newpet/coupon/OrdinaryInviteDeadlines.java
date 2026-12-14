package com.newpet.coupon;

import java.time.Duration;
import java.time.Instant;

/** Read-only classification of independent retention windows; there is no cleanup operation here. */
final class OrdinaryInviteDeadlines {
    private static final Duration ORIGINAL_SESSION_WINDOW = Duration.ofHours(12);
    private static final Duration SESSION_HISTORY_GRACE = Duration.ofDays(7);
    private static final Duration ORDINARY_CODE_WINDOW = Duration.ofHours(72);

    enum RetentionReview {
        KEEP,
        HOLD_UNVERIFIED,
        DUE_FOR_DRY_RUN_REVIEW
    }

    // "Verified" refers to the same ordinary invite, store and replay envelope. A staff
    // invitation, an unrelated record, or a loose timestamp match is not sufficient.
    enum OrdinaryCiphertextLink {
        VERIFIED_ORDINARY_CODE_ENVELOPE,
        OTHER_OR_UNPROVEN
    }

    record SessionHistory(Instant issuedAt, Instant originalHardExpiresAt) {}

    record OrdinaryCiphertext(OrdinaryCiphertextLink link, Instant originalIssuedAt,
                              Instant originalCodeExpiresAt, Instant replayUntil) {}

    private OrdinaryInviteDeadlines() {}

    static boolean hasCanonicalCodeWindow(Instant issuedAt, Instant expiresAt) {
        return hasWindow(issuedAt, expiresAt, ORDINARY_CODE_WINDOW);
    }

    static boolean issuedBy(Instant issuedAt, Instant asOf) {
        return issuedAt != null && asOf != null && !asOf.isBefore(issuedAt);
    }

    /** Uses persisted UTC hard expiry, not idle expiry, revocation time, or a new login. */
    static RetentionReview reviewSessionHistory(SessionHistory session, Instant asOf) {
        if (session == null
                || !hasWindow(session.issuedAt(), session.originalHardExpiresAt(), ORIGINAL_SESSION_WINDOW)
                || !issuedBy(session.issuedAt(), asOf)) {
            return RetentionReview.HOLD_UNVERIFIED;
        }
        // "More than seven days" is strict; at the instant of equality the row remains.
        // Compare elapsed duration rather than computing a possibly overflowing timestamp.
        return Duration.between(session.originalHardExpiresAt(), asOf).compareTo(SESSION_HISTORY_GRACE) > 0
                ? RetentionReview.DUE_FOR_DRY_RUN_REVIEW : RetentionReview.KEEP;
    }

    /** The independent ciphertext is due at replay_until, never at the session history cutoff. */
    static RetentionReview reviewOrdinaryCiphertext(OrdinaryCiphertext cipher, Instant asOf) {
        if (cipher == null || cipher.link() != OrdinaryCiphertextLink.VERIFIED_ORDINARY_CODE_ENVELOPE
                || !hasCanonicalCodeWindow(cipher.originalIssuedAt(), cipher.originalCodeExpiresAt())
                || !cipher.originalCodeExpiresAt().equals(cipher.replayUntil())
                || !issuedBy(cipher.originalIssuedAt(), asOf)) {
            return RetentionReview.HOLD_UNVERIFIED;
        }
        return asOf.isBefore(cipher.replayUntil())
                ? RetentionReview.KEEP : RetentionReview.DUE_FOR_DRY_RUN_REVIEW;
    }

    private static boolean hasWindow(Instant from, Instant to, Duration required) {
        return from != null && to != null && Duration.between(from, to).equals(required);
    }
}
