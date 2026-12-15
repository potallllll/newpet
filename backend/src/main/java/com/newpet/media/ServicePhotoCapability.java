package com.newpet.media;

import java.net.URI;
import java.time.Instant;
import java.util.Optional;

/**
 * Private service_photo authority. No implementation is registered in the application.
 * A future implementation needs the real session/app registry, V002 ownership and
 * attachment facts, an isolated object verifier, and the protected gateway.
 *
 * Storage reads must be scoped to the current authenticated actor or original
 * bound order/pet. Changes in session, attachment, scope or version fail closed.
 * Never store the signed URL, bearer, raw image, or object credentials in an
 * idempotency receipt or business audit. No remote I/O while holding business locks.
 */
public interface ServicePhotoCapability {
    /** Internal reference to the already authenticated session; not an access token. */
    record SessionRef(String tokenDigestHex) {
        @Override public String toString() { return "SessionRef[redacted]"; }
    }

    /** From the current session and enabled app registry, never client input. */
    record Subject(SessionRef session, String appId, String audience, String user,
                   String store, String staff, Instant validUntil) {
        @Override public String toString() { return "MediaSubject[redacted]"; }
    }

    record Origin(String store, String user, String staff, String appId) {
        @Override public String toString() { return "MediaOrigin[redacted]"; }
    }

    enum State { PENDING, VERIFIED, REVOKED }

    record Intent(String mediaId, Origin origin, MediaIntentInput input, Instant issuedAt, State state) {}

    /** Trusted evidence only; not an assertion sent by the miniapp. */
    record Verification(String immutableVersion, String sha256, MediaIntentInput.Mime actualMime,
                        int actualBytes, Instant verifiedAt, boolean decoded, boolean scanPassed) {
        @Override public String toString() { return "MediaVerification[redacted]"; }
    }

    /** The original verified fact committed or replayed under the authorized completion key. */
    record Completion(Intent intent, Verification evidence) {}

    enum Group { SKIN, EARS, EYES, MOUTH, NAILS, COAT, FULL_BODY }
    enum Side { BEFORE, AFTER }
    record Slot(Group group, Side side) {}
    enum ServiceState { NOT_STARTED, IN_PROGRESS, COMPLETED, CANCELLED, INTERRUPTED }

    record Attachment(String attachmentId, String store, String mediaId, String resourceKind,
                      String serviceId, Slot slot, boolean active) {}

    /** Actual original service/order/pet projection including the current slot's media_ref. */
    record Original(String store, String serviceId, String orderId, String petId, Slot slot,
                    String slotMediaId, String customerUser, String petOwner, boolean customerBound,
                    ServiceState state, long resultRevision) {}

    record Photo(Intent asset, Verification evidence, Attachment attachment, Original original) {}

    record Link(URI url, Instant expiresAt) {
        @Override public String toString() { return "MediaLink[redacted]"; }
    }

    Optional<Subject> currentSubject(SessionRef authenticatedSession);

    /**
     * Recheck current scope; key is scoped to action + app + store + initiating
     * identity. Same key and canonical input preserves the original ID/deadline;
     * a different input conflicts. This reserves metadata only, with no URL.
     */
    Intent reserve(Subject subject, MediaIntentInput input, String key);

    /**
     * Recheck the pending intent/current subject and return only its original
     * quarantined draft upload capability. A declaration is not eligibility
     * to verify, attach or download; never sign an already verified intent.
     */
    Link upload(Subject subject, Intent pending, Instant originalDeadline);

    Optional<Intent> ownedIntent(Subject subject, String mediaId);

    /**
     * Verify the actual immutable version, decode, size and content scan before
     * committing. Recheck current authority, intent and time at commit. Same-key
     * completed replay must return the original fact without inspecting another
     * object version or writing again. No reenabling revoked or expired intent.
     */
    Completion complete(Subject subject, Intent original, String key);

    Optional<Photo> attachedPhoto(Subject subject, String mediaId);

    /**
     * Recheck the exact subject and current photo facts before issuing a
     * session-bound gateway ticket. The gateway must recheck at first byte
     * (also for previously issued tickets) and serve only the verified version.
     * Direct object-store GET URLs are not allowed.
     */
    Link download(Subject subject, Photo current, Instant deadline);
}
