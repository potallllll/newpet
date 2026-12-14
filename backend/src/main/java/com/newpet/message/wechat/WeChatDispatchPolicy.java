package com.newpet.message.wechat;

import java.time.Duration;
import java.time.Instant;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;

/**
 * Pure, opt-in decision model for the future WeChat subscription adapter. Not a Spring bean.
 * It produces recommendations, not SQL writes, network calls, or authorizations from client data.
 */
final class WeChatDispatchPolicy {
    static final Duration PARENT_LEASE_TERM = Duration.ofSeconds(30);
    private static final Duration REQUEST_BUDGET = Duration.ofSeconds(5);
    private static final int[] BACKOFF_SECONDS = {5, 30, 120, 300, 900, 1800, 3600};
    static final int MAX_ATTEMPTS = BACKOFF_SECONDS.length + 1;

    enum Audience { CUSTOMER, STAFF }
    enum Fact { CONFIRMED, DENIED, UNKNOWN }
    enum Consent { GRANTED, NO_GRANT, REVOKED, UNKNOWN }
    enum Phase { READY, RETRY, SENDING, SENT, SKIPPED, NEEDS_REVIEW }
    enum Outcome { VERIFIED_DELIVERED, VERIFIED_UNSENT_RETRYABLE, VERIFIED_UNSENT_FINAL, UNKNOWN }
    enum Action {
        NO_CHANGE, STATION_ONLY, WAIT_FOR_STATION, RECORD_INTENT,
        SKIP_KNOWN_UNSENT, NEEDS_REVIEW, MARK_SENT, RETRY_KNOWN_UNSENT, REQUEUE_UNSTARTED
    }
    enum Reason {
        CLOSED, NOT_UNSTARTED, NOT_SENDING, NO_PARENT_LEASE, LEASE_INACTIVE, INSUFFICIENT_LEASE_BUDGET,
        STATION_NOT_CONFIRMED, SCOPE_MISMATCH, SCOPE_INELIGIBLE, SCOPE_UNVERIFIED,
        NO_ORIGINAL_PROOF, AUTHORITY_UNAVAILABLE, AUTH_ORDER_UNPROVEN, LATER_GRANT_NOT_FOR_EVENT,
        WITHDRAWN, NO_CONSENT, EXPIRED_CONSENT, QUALIFIED, RESULT_UNCONFIRMED,
        VERIFIED_DELIVERED, VERIFIED_UNSENT, ATTEMPT_BUDGET, LEASE_STILL_ACTIVE,
        UNSTARTED_LEASE_EXPIRED, IN_FLIGHT_LEASE_LOST, INSUFFICIENT_CONSENT_BUDGET
    }

    // Keys are opaque, internal and case-sensitive. The channel is fixed to WeChat subscription.
    record Scope(String store, String recipient, Audience audience, String appSlot,
                 long bindingGeneration, String template, String eventType) {
        Scope {
            requireKey(store);
            requireKey(recipient);
            Objects.requireNonNull(audience);
            requireKey(appSlot);
            if (bindingGeneration < 1) throw new IllegalArgumentException("No binding generation");
            requireKey(template);
            requireKey(eventType);
        }
    }

    record Target(String event, String stableDeliveryKey, Scope scope) {
        Target {
            requireKey(event);
            requireKey(stableDeliveryKey);
            Objects.requireNonNull(scope);
        }
    }

    record Version(long sequence, long withdrawalFence) {
        Version {
            if (sequence < 1 || withdrawalFence < 0 || withdrawalFence > sequence)
                throw new IllegalArgumentException("Invalid source order");
        }
    }

    /** Presence attests that the grant was valid for this target when the original event was committed. */
    record EventGrant(Target target, Version version, Instant capturedAt, Instant expiresAt) {
        EventGrant {
            Objects.requireNonNull(target);
            Objects.requireNonNull(version);
            Objects.requireNonNull(capturedAt);
            Objects.requireNonNull(expiresAt);
            if (!capturedAt.isBefore(expiresAt)) throw new IllegalArgumentException("Invalid evidence window");
        }
    }

    record StationFacts(Target target, Fact visibleProjection, Fact currentRecipient, Fact allowedTemplate) {
        StationFacts {
            Objects.requireNonNull(target);
            Objects.requireNonNull(visibleProjection);
            Objects.requireNonNull(currentRecipient);
            Objects.requireNonNull(allowedTemplate);
        }
    }

    record Authorization(Target target, Version version, Consent consent, Instant expiresAt) {
        Authorization {
            Objects.requireNonNull(target);
            Objects.requireNonNull(version);
            Objects.requireNonNull(consent);
        }
    }

    /**
     * Future adapter boundary only. Return the latest independently verified, correctly ordered view
     * for the exact target; empty if no such view can be proven. Never derive it from a client
     * gesture, an account grouping, or a local counter. Read it again at every evaluation.
     */
    @FunctionalInterface
    interface AuthorizationReader {
        Optional<Authorization> readCurrent(Target target) throws AuthorityUnavailable;
    }
    static final class AuthorityUnavailable extends Exception {}

    record ParentLease(UUID token, Instant until) {
        ParentLease {
            Objects.requireNonNull(token);
            Objects.requireNonNull(until);
        }
        static ParentLease initial(UUID token, Instant authoritativeNow) {
            return new ParentLease(token, authoritativeNow.plus(PARENT_LEASE_TERM));
        }
    }

    // UUID is only a value carrier for the two independently assigned 128-bit token values.
    record Attempt(Target target, int ordinal, UUID parentToken, UUID sendToken) {
        Attempt {
            Objects.requireNonNull(target);
            Objects.requireNonNull(parentToken);
            Objects.requireNonNull(sendToken);
            if (ordinal < 1 || ordinal > MAX_ATTEMPTS) throw new IllegalArgumentException("Invalid attempt");
        }
    }

    record Delivery(Target target, EventGrant atCreation, Phase phase, int attempts, Attempt sending) {
        Delivery {
            Objects.requireNonNull(target);
            Objects.requireNonNull(phase);
            if (attempts < 0 || attempts > MAX_ATTEMPTS
                    || (phase == Phase.READY && attempts != 0)
                    || (phase == Phase.RETRY && (attempts == 0 || attempts >= MAX_ATTEMPTS))
                    || (phase == Phase.SENDING) != (sending != null)
                    || (sending != null && (!target.equals(sending.target()) || attempts != sending.ordinal()))) {
                throw new IllegalArgumentException("Invalid delivery snapshot");
            }
        }
        boolean unstarted() {
            return phase == Phase.READY || phase == Phase.RETRY;
        }
    }

    /** A future verifier determines the outcome; mere provider acknowledgement is not delivery proof. */
    record Receipt(Attempt correlation, Outcome outcome) {
        Receipt {
            Objects.requireNonNull(outcome);
        }
    }

    record RetryWindow(Duration minimum, Duration maximum) {}

    record Decision(Action action, Reason reason, RetryWindow retryWindow) {
        static Decision of(Action action, Reason reason) {
            return new Decision(action, reason, null);
        }
    }

    private final AuthorizationReader authority;

    /** With no authority deliberately supplied, this model does not admit any external work. */
    WeChatDispatchPolicy() {
        authority = null;
    }

    WeChatDispatchPolicy(AuthorizationReader authority) {
        this.authority = Objects.requireNonNull(authority);
    }

    /**
     * Evaluates admission of an unsent attempt. The caller must read one authoritative transaction
     * snapshot and supply database time. RECORD_INTENT is not permission to call a network service.
     */
    Decision beforeIntent(Delivery delivery, StationFacts station, ParentLease parent, UUID parentToken, Instant now) {
        Objects.requireNonNull(now);
        if (!delivery.unstarted()) return Decision.of(Action.NO_CHANGE, Reason.NOT_UNSTARTED);
        if (authority == null) return Decision.of(Action.STATION_ONLY, Reason.CLOSED);
        if (!owns(parent, parentToken, now)) return Decision.of(Action.NO_CHANGE, Reason.LEASE_INACTIVE);
        if (Duration.between(now, parent.until()).compareTo(REQUEST_BUDGET) <= 0)
            return Decision.of(Action.NO_CHANGE, Reason.INSUFFICIENT_LEASE_BUDGET);
        Target target = delivery.target();
        if (station == null) return Decision.of(Action.WAIT_FOR_STATION, Reason.STATION_NOT_CONFIRMED);
        if (!target.equals(station.target())) return hold(Reason.SCOPE_MISMATCH);
        if (station.visibleProjection() != Fact.CONFIRMED)
            return Decision.of(Action.WAIT_FOR_STATION, Reason.STATION_NOT_CONFIRMED);
        if (station.currentRecipient() == Fact.DENIED || station.allowedTemplate() == Fact.DENIED)
            return Decision.of(Action.SKIP_KNOWN_UNSENT, Reason.SCOPE_INELIGIBLE);
        if (station.currentRecipient() != Fact.CONFIRMED || station.allowedTemplate() != Fact.CONFIRMED)
            return hold(Reason.SCOPE_UNVERIFIED);
        EventGrant original = delivery.atCreation();
        if (original == null) return hold(Reason.NO_ORIGINAL_PROOF);
        if (!target.equals(original.target())) return hold(Reason.SCOPE_MISMATCH);
        Version eventVersion = original.version();
        if (now.isBefore(original.capturedAt()) || eventVersion.sequence() == eventVersion.withdrawalFence())
            return hold(Reason.AUTH_ORDER_UNPROVEN);

        Authorization current;
        try {
            var snapshot = authority.readCurrent(target);
            current = snapshot == null ? null : snapshot.orElse(null);
        } catch (AuthorityUnavailable | RuntimeException unavailable) {
            return hold(Reason.AUTHORITY_UNAVAILABLE);
        }
        if (current == null) return hold(Reason.AUTHORITY_UNAVAILABLE);
        if (!target.equals(current.target())) return hold(Reason.SCOPE_MISMATCH);
        Version live = current.version();
        if (live.sequence() < eventVersion.sequence() || live.withdrawalFence() < eventVersion.withdrawalFence())
            return hold(Reason.AUTH_ORDER_UNPROVEN);
        if (live.withdrawalFence() > eventVersion.withdrawalFence()
                || live.withdrawalFence() == live.sequence() || current.consent() == Consent.REVOKED) {
            return Decision.of(Action.SKIP_KNOWN_UNSENT, Reason.WITHDRAWN);
        }
        if (current.consent() == Consent.NO_GRANT)
            return Decision.of(Action.SKIP_KNOWN_UNSENT, Reason.NO_CONSENT);
        if (current.consent() != Consent.GRANTED || current.expiresAt() == null)
            return hold(Reason.AUTH_ORDER_UNPROVEN);
        // Without a proved event-specific continuation, a fresh grant does not cover older work.
        if (live.sequence() != eventVersion.sequence()) return hold(Reason.LATER_GRANT_NOT_FOR_EVENT);
        Instant expiry = current.expiresAt().isBefore(original.expiresAt())
                ? current.expiresAt() : original.expiresAt();
        if (!now.isBefore(expiry)) return Decision.of(Action.SKIP_KNOWN_UNSENT, Reason.EXPIRED_CONSENT);
        if (Duration.between(now, expiry).compareTo(REQUEST_BUDGET) <= 0)
            return hold(Reason.INSUFFICIENT_CONSENT_BUDGET);
        return Decision.of(Action.RECORD_INTENT, Reason.QUALIFIED);
    }

    /**
     * Only a worker still owning an exact live parent lease and persisted child intent can submit
     * a result. Unknown or unrelated receipts hold the original delivery, even when authority changed.
     */
    Decision finish(Delivery delivery, ParentLease parent, Attempt worker, Receipt receipt, Instant now) {
        Objects.requireNonNull(now);
        if (delivery.phase() != Phase.SENDING) return Decision.of(Action.NO_CHANGE, Reason.NOT_SENDING);
        Attempt saved = delivery.sending();
        if (!saved.equals(worker) || !owns(parent, saved.parentToken(), now))
            return Decision.of(Action.NO_CHANGE, Reason.LEASE_INACTIVE);
        if (receipt == null || !saved.equals(receipt.correlation())) return hold(Reason.RESULT_UNCONFIRMED);
        return switch (receipt.outcome()) {
            case UNKNOWN -> hold(Reason.RESULT_UNCONFIRMED);
            case VERIFIED_DELIVERED -> Decision.of(Action.MARK_SENT, Reason.VERIFIED_DELIVERED);
            case VERIFIED_UNSENT_FINAL -> Decision.of(Action.SKIP_KNOWN_UNSENT, Reason.VERIFIED_UNSENT);
            case VERIFIED_UNSENT_RETRYABLE -> retry(saved.ordinal());
        };
    }

    /** Called only by a recovery owner reading the current parent/child snapshot together. */
    Decision recover(Delivery delivery, ParentLease observed, Instant now) {
        Objects.requireNonNull(now);
        if (delivery.phase() == Phase.SENDING) {
            if (owns(observed, delivery.sending().parentToken(), now))
                return Decision.of(Action.NO_CHANGE, Reason.LEASE_STILL_ACTIVE);
            return hold(Reason.IN_FLIGHT_LEASE_LOST);
        }
        if (!delivery.unstarted()) return Decision.of(Action.NO_CHANGE, Reason.NOT_UNSTARTED);
        if (observed == null) return Decision.of(Action.NO_CHANGE, Reason.NO_PARENT_LEASE);
        if (now.isBefore(observed.until())) return Decision.of(Action.NO_CHANGE, Reason.LEASE_STILL_ACTIVE);
        return Decision.of(Action.REQUEUE_UNSTARTED, Reason.UNSTARTED_LEASE_EXPIRED);
    }

    private static boolean owns(ParentLease lease, UUID token, Instant now) {
        return lease != null && lease.token().equals(token) && now.isBefore(lease.until());
    }

    private static Decision retry(int attempts) {
        if (attempts >= MAX_ATTEMPTS) return hold(Reason.ATTEMPT_BUDGET);
        int base = BACKOFF_SECONDS[attempts - 1];
        return new Decision(Action.RETRY_KNOWN_UNSENT, Reason.VERIFIED_UNSENT,
                new RetryWindow(Duration.ofSeconds(base), Duration.ofMillis(base * 1200L)));
    }

    private static Decision hold(Reason reason) {
        return Decision.of(Action.NEEDS_REVIEW, reason);
    }

    private static void requireKey(String value) {
        if (value == null || value.isBlank()) throw new IllegalArgumentException("Missing internal key");
    }
}
