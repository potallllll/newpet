package com.newpet.message.wechat;

import static com.newpet.message.wechat.WeChatDispatchPolicy.*;
import static org.junit.jupiter.api.Assertions.*;

import java.time.Duration;
import java.time.Instant;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.EnumSource;
import org.junit.jupiter.params.provider.MethodSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.context.annotation.ClassPathScanningCandidateComponentProvider;

class WeChatDispatchPolicyTest {
    private static final Instant NOW = Instant.parse("2026-12-14T07:00:00Z");
    private static final Instant VALID = NOW.plusSeconds(60);
    private static final UUID PARENT = new UUID(0, 1), OTHER_PARENT = new UUID(0, 2);
    private static final UUID CHILD = new UUID(0, 3), OTHER_CHILD = new UUID(0, 4);
    private static final ParentLease LEASE = ParentLease.initial(PARENT, NOW);
    private static final Scope SCOPE = new Scope("store-slot", "first-recipient", Audience.CUSTOMER,
            "customer-app-slot", 3, "template-slot", "fixture-notice");
    private static final Target TARGET = new Target("first-event", "first-delivery-key", SCOPE);
    private static final Version ORIGINAL = new Version(12, 10);
    private static final EventGrant PROOF = new EventGrant(TARGET, ORIGINAL, NOW.minusSeconds(10), VALID);
    private static final StationFacts STATION = facts(TARGET, Fact.CONFIRMED, Fact.CONFIRMED, Fact.CONFIRMED);
    private static final Delivery READY = new Delivery(TARGET, PROOF, Phase.READY, 0, null);

    static StationFacts facts(Target target, Fact station, Fact recipient, Fact template) {
        return new StationFacts(target, station, recipient, template);
    }

    static Authorization auth(Target t, Version v, Consent status, Instant expiry) {
        return new Authorization(t, v, status, expiry);
    }

    static WeChatDispatchPolicy policy(Authorization auth) {
        return new WeChatDispatchPolicy(target -> Optional.ofNullable(auth));
    }

    static Decision before(WeChatDispatchPolicy policy) {
        return policy.beforeIntent(READY, STATION, LEASE, PARENT, NOW);
    }

    static Decision expected(Action action, Reason reason) {
        return Decision.of(action, reason);
    }

    static Attempt attempt(int n) { return new Attempt(TARGET, n, PARENT, CHILD); }

    static Delivery sending(int n) {
        return new Delivery(TARGET, PROOF, Phase.SENDING, n, attempt(n));
    }

    static WeChatDispatchPolicy noRead() {
        return new WeChatDispatchPolicy(target -> fail("This path must not read external authorization"));
    }

    @Test void defaultIsStationOnlyEvenWithAllTheLocalFacts() {
        assertEquals(expected(Action.STATION_ONLY, Reason.CLOSED), before(new WeChatDispatchPolicy()));
    }

    @Test void springDefaultScanningFindsNoDispatchComponentInThisPackage() {
        var scanner = new ClassPathScanningCandidateComponentProvider(true);
        assertTrue(scanner.findCandidateComponents(WeChatDispatchPolicy.class.getPackageName()).isEmpty());
    }

    @Test void authoritativeEventGrantAndVisibleStationAllowRecordingAnIntentOnly() {
        var reads = new AtomicInteger();
        var p = new WeChatDispatchPolicy(target -> {
            assertEquals(TARGET, target);
            reads.incrementAndGet();
            return Optional.of(auth(target, ORIGINAL, Consent.GRANTED, VALID));
        });
        assertEquals(expected(Action.RECORD_INTENT, Reason.QUALIFIED), before(p));
        var retry = new Delivery(TARGET, PROOF, Phase.RETRY, 1, null);
        assertEquals(expected(Action.RECORD_INTENT, Reason.QUALIFIED),
                p.beforeIntent(retry, STATION, LEASE, PARENT, NOW));
        assertEquals(2, reads.get());
    }

    @Test void waitForRealVisibleStationProjectionBeforeConsultingTheAuthority() {
        var p = noRead();
        var wait = expected(Action.WAIT_FOR_STATION, Reason.STATION_NOT_CONFIRMED);
        assertEquals(wait, p.beforeIntent(READY, null, LEASE, PARENT, NOW));
        for (Fact v : new Fact[]{Fact.DENIED, Fact.UNKNOWN})
            assertEquals(wait, p.beforeIntent(READY, facts(TARGET, v, Fact.CONFIRMED, Fact.CONFIRMED),
                    LEASE, PARENT, NOW));
    }

    @Test void currentRecipientAndTemplateApprovalAreIndependentHardGates() {
        var p = noRead();
        for (Fact v : new Fact[]{Fact.DENIED, Fact.UNKNOWN}) {
            var denied = v == Fact.DENIED
                    ? expected(Action.SKIP_KNOWN_UNSENT, Reason.SCOPE_INELIGIBLE)
                    : expected(Action.NEEDS_REVIEW, Reason.SCOPE_UNVERIFIED);
            assertEquals(denied, p.beforeIntent(READY, facts(TARGET, Fact.CONFIRMED, v, Fact.CONFIRMED),
                    LEASE, PARENT, NOW));
            assertEquals(denied, p.beforeIntent(READY, facts(TARGET, Fact.CONFIRMED, Fact.CONFIRMED, v),
                    LEASE, PARENT, NOW));
        }
    }

    static Stream<Arguments> differentTargets() {
        return Stream.of(
                Arguments.of("another event", new Target("second-event", TARGET.stableDeliveryKey(), SCOPE)),
                Arguments.of("another stable key", new Target(TARGET.event(), "second-key", SCOPE)),
                Arguments.of("another store", target(new Scope("second-store", SCOPE.recipient(), SCOPE.audience(),
                        SCOPE.appSlot(), SCOPE.bindingGeneration(), SCOPE.template(), SCOPE.eventType()))),
                Arguments.of("another recipient", target(new Scope(SCOPE.store(), "second-recipient", SCOPE.audience(),
                        SCOPE.appSlot(), SCOPE.bindingGeneration(), SCOPE.template(), SCOPE.eventType()))),
                Arguments.of("another audience", target(new Scope(SCOPE.store(), SCOPE.recipient(), Audience.STAFF,
                        SCOPE.appSlot(), SCOPE.bindingGeneration(), SCOPE.template(), SCOPE.eventType()))),
                Arguments.of("another app slot", target(new Scope(SCOPE.store(), SCOPE.recipient(), SCOPE.audience(),
                        "different-app-slot", SCOPE.bindingGeneration(), SCOPE.template(), SCOPE.eventType()))),
                Arguments.of("rebound identity", target(new Scope(SCOPE.store(), SCOPE.recipient(), SCOPE.audience(),
                        SCOPE.appSlot(), 4, SCOPE.template(), SCOPE.eventType()))),
                Arguments.of("another template", target(new Scope(SCOPE.store(), SCOPE.recipient(), SCOPE.audience(),
                        SCOPE.appSlot(), SCOPE.bindingGeneration(), "second-template", SCOPE.eventType()))),
                Arguments.of("another event kind", target(new Scope(SCOPE.store(), SCOPE.recipient(), SCOPE.audience(),
                        SCOPE.appSlot(), SCOPE.bindingGeneration(), SCOPE.template(), "other-kind"))));
    }

    static Target target(Scope scope) { return new Target(TARGET.event(), TARGET.stableDeliveryKey(), scope); }

    @ParameterizedTest(name = "{0}")
    @MethodSource("differentTargets")
    void projectedFactOriginalGrantAndCurrentProofMustBelongToTheExactTarget(String label, Target different) {
        var mismatch = expected(Action.NEEDS_REVIEW, Reason.SCOPE_MISMATCH);
        assertEquals(mismatch, noRead().beforeIntent(READY,
                facts(different, Fact.CONFIRMED, Fact.CONFIRMED, Fact.CONFIRMED), LEASE, PARENT, NOW));
        var differentOriginal = new Delivery(TARGET, new EventGrant(different, ORIGINAL, NOW.minusSeconds(10), VALID), Phase.READY, 0, null);
        assertEquals(mismatch, noRead().beforeIntent(differentOriginal, STATION, LEASE, PARENT, NOW));
        assertEquals(mismatch, before(policy(auth(different, ORIGINAL, Consent.GRANTED, VALID))));
    }

    @Test void missingEventCreationProofCannotBeRebuiltFromTheCurrentGrant() {
        var row = new Delivery(TARGET, null, Phase.READY, 0, null);
        assertEquals(expected(Action.NEEDS_REVIEW, Reason.NO_ORIGINAL_PROOF),
                noRead().beforeIntent(row, STATION, LEASE, PARENT, NOW));
        var atFence = new Delivery(TARGET, new EventGrant(TARGET, new Version(12, 12), NOW.minusSeconds(10), VALID), Phase.READY, 0, null);
        assertEquals(expected(Action.NEEDS_REVIEW, Reason.AUTH_ORDER_UNPROVEN),
                noRead().beforeIntent(atFence, STATION, LEASE, PARENT, NOW));
    }

    @Test void unverifiedSourcesExplicitlyHoldRatherThanInferAGrant() {
        var unavailable = expected(Action.NEEDS_REVIEW, Reason.AUTHORITY_UNAVAILABLE);
        assertEquals(unavailable, before(policy(null)));
        assertEquals(unavailable, before(new WeChatDispatchPolicy(t -> { throw new AuthorityUnavailable(); })));
        assertEquals(unavailable, before(new WeChatDispatchPolicy(t -> null)));
        assertEquals(unavailable, before(new WeChatDispatchPolicy(t -> { throw new IllegalStateException(); })));
        var unordered = expected(Action.NEEDS_REVIEW, Reason.AUTH_ORDER_UNPROVEN);
        assertEquals(unordered, before(policy(auth(TARGET, ORIGINAL, Consent.UNKNOWN, VALID))));
        assertEquals(unordered, before(policy(auth(TARGET, ORIGINAL, Consent.GRANTED, null))));
        assertEquals(unordered, before(policy(auth(TARGET, new Version(11, 10), Consent.GRANTED, VALID))));
        assertEquals(unordered, before(policy(auth(TARGET, new Version(13, 9), Consent.GRANTED, VALID))));
    }

    @Test void twoReadersSeeWithdrawalBeforeTheNextIntentNoOldEventReactivation() {
        var current = new AtomicReference<>(auth(TARGET, ORIGINAL, Consent.GRANTED, VALID));
        var first = new WeChatDispatchPolicy(t -> Optional.of(current.get()));
        var second = new WeChatDispatchPolicy(t -> Optional.of(current.get()));
        assertEquals(Action.RECORD_INTENT, before(first).action());
        var withdrawn = expected(Action.SKIP_KNOWN_UNSENT, Reason.WITHDRAWN);
        current.set(auth(TARGET, new Version(12, 12), Consent.GRANTED, VALID));
        assertEquals(withdrawn, before(second)); // Withdrawal wins even against the same-version grant.
        current.set(auth(TARGET, new Version(13, 12), Consent.REVOKED, null));
        assertEquals(withdrawn, before(first));
        current.set(auth(TARGET, new Version(14, 12), Consent.GRANTED, VALID));
        assertEquals(withdrawn, before(second)); // Even a later grant did not reopen the first event.
        var fresh = new Target("fresh-event", "fresh-key", SCOPE);
        Version newGrant = new Version(14, 12);
        var event = new Delivery(fresh, new EventGrant(fresh, newGrant, NOW, VALID), Phase.READY, 0, null);
        current.set(auth(fresh, newGrant, Consent.GRANTED, VALID));
        assertEquals(Action.RECORD_INTENT, second.beforeIntent(event,
                facts(fresh, Fact.CONFIRMED, Fact.CONFIRMED, Fact.CONFIRMED), LEASE, PARENT, NOW).action());
    }

    @Test void noConsentAndLaterNonWithdrawalGrantStaySeparated() {
        assertEquals(expected(Action.SKIP_KNOWN_UNSENT, Reason.NO_CONSENT),
                before(policy(auth(TARGET, ORIGINAL, Consent.NO_GRANT, null))));
        assertEquals(expected(Action.NEEDS_REVIEW, Reason.LATER_GRANT_NOT_FOR_EVENT),
                before(policy(auth(TARGET, new Version(13, 10), Consent.GRANTED, VALID))));
    }

    @Test void expiryAndMinimumRequestBudgetAreBothStrict() {
        assertEquals(NOW.plusSeconds(30), LEASE.until());
        assertEquals(expected(Action.NO_CHANGE, Reason.LEASE_INACTIVE),
                noRead().beforeIntent(READY, STATION, LEASE, PARENT, LEASE.until()));
        assertEquals(expected(Action.NO_CHANGE, Reason.LEASE_INACTIVE),
                noRead().beforeIntent(READY, STATION, LEASE, OTHER_PARENT, NOW));
        assertEquals(expected(Action.NO_CHANGE, Reason.INSUFFICIENT_LEASE_BUDGET),
                noRead().beforeIntent(READY, STATION, LEASE, PARENT, NOW.plusSeconds(25)));
        assertEquals(Action.RECORD_INTENT, policy(auth(TARGET, ORIGINAL, Consent.GRANTED, VALID)).beforeIntent(
                READY, STATION, LEASE, PARENT, NOW.plusSeconds(25).minusMillis(1)).action());
        assertEquals(expected(Action.SKIP_KNOWN_UNSENT, Reason.EXPIRED_CONSENT),
                before(policy(auth(TARGET, ORIGINAL, Consent.GRANTED, NOW))));
        assertEquals(expected(Action.NEEDS_REVIEW, Reason.INSUFFICIENT_CONSENT_BUDGET),
                before(policy(auth(TARGET, ORIGINAL, Consent.GRANTED, NOW.plusSeconds(5)))));
        assertEquals(Action.RECORD_INTENT,
                before(policy(auth(TARGET, ORIGINAL, Consent.GRANTED, NOW.plusMillis(5001)))).action());
    }

    @Test void aCurrentGrantCannotExtendTheOriginalWindowAndFutureEvidenceIsUnproven() {
        var p = policy(auth(TARGET, ORIGINAL, Consent.GRANTED, VALID));
        var expired = new EventGrant(TARGET, ORIGINAL, NOW.minusSeconds(10), NOW);
        var future = new EventGrant(TARGET, ORIGINAL, NOW.plusSeconds(1), VALID);
        assertEquals(expected(Action.SKIP_KNOWN_UNSENT, Reason.EXPIRED_CONSENT),
                p.beforeIntent(new Delivery(TARGET, expired, Phase.READY, 0, null), STATION, LEASE, PARENT, NOW));
        assertEquals(expected(Action.NEEDS_REVIEW, Reason.AUTH_ORDER_UNPROVEN),
                noRead().beforeIntent(new Delivery(TARGET, future, Phase.READY, 0, null),
                        STATION, LEASE, PARENT, NOW));
    }

    @Test void verifiableCurrentReceiptCanCloseEvenWhenAuthorityIsNotAvailable() {
        var p = new WeChatDispatchPolicy();
        var own = attempt(1);
        assertEquals(expected(Action.MARK_SENT, Reason.VERIFIED_DELIVERED), p.finish(sending(1), LEASE, own,
                new Receipt(own, Outcome.VERIFIED_DELIVERED), NOW));
        assertEquals(expected(Action.SKIP_KNOWN_UNSENT, Reason.VERIFIED_UNSENT), p.finish(sending(1), LEASE, own,
                new Receipt(own, Outcome.VERIFIED_UNSENT_FINAL), NOW));
    }

    @Test void neitherStaleParentNorStaleChildCanWriteBack() {
        var p = noRead();
        var saved = attempt(2);
        var confirmed = new Receipt(saved, Outcome.VERIFIED_DELIVERED);
        var stale = expected(Action.NO_CHANGE, Reason.LEASE_INACTIVE);
        var oldParent = ParentLease.initial(OTHER_PARENT, NOW);
        assertEquals(stale, p.finish(sending(2), oldParent, saved, confirmed, NOW));
        assertEquals(stale, p.finish(sending(2), LEASE,
                new Attempt(TARGET, 2, PARENT, OTHER_CHILD), confirmed, NOW));
        assertEquals(stale, p.finish(sending(2), LEASE,
                new Attempt(TARGET, 1, PARENT, CHILD), confirmed, NOW));
        assertEquals(stale, p.finish(sending(2), LEASE, saved, confirmed, LEASE.until()));
    }

    @Test void unknownMissingUnverifiableOrMismatchedReceiptsOnlyHold() {
        var p = noRead();
        var own = attempt(2);
        var review = expected(Action.NEEDS_REVIEW, Reason.RESULT_UNCONFIRMED);
        assertEquals(review, p.finish(sending(2), LEASE, own, null, NOW));
        assertEquals(review, p.finish(sending(2), LEASE, own, new Receipt(own, Outcome.UNKNOWN), NOW));
        assertEquals(review, p.finish(sending(2), LEASE, own, new Receipt(null, Outcome.VERIFIED_DELIVERED), NOW));
        assertEquals(review, p.finish(sending(2), LEASE, own,
                new Receipt(attempt(1), Outcome.VERIFIED_DELIVERED), NOW));
        var job = new Attempt(new Target("another-event", "another-key", SCOPE), 2, PARENT, CHILD);
        assertEquals(review, p.finish(sending(2), LEASE, own, new Receipt(job, Outcome.VERIFIED_DELIVERED), NOW));
    }

    @ParameterizedTest
    @ValueSource(ints = {1, 2, 3, 4, 5, 6, 7, 8})
    void retriesRequireVerifiedUnsentEvidenceAndRemainBounded(int ordinal) {
        var attempt = attempt(ordinal);
        Decision d = noRead().finish(sending(ordinal), LEASE, attempt,
                new Receipt(attempt, Outcome.VERIFIED_UNSENT_RETRYABLE), NOW);
        if (ordinal == 8) {
            assertEquals(expected(Action.NEEDS_REVIEW, Reason.ATTEMPT_BUDGET), d);
        } else {
            long seconds = new long[]{5, 30, 120, 300, 900, 1800, 3600}[ordinal - 1];
            assertEquals(new Decision(Action.RETRY_KNOWN_UNSENT, Reason.VERIFIED_UNSENT,
                    new RetryWindow(Duration.ofSeconds(seconds), Duration.ofMillis(seconds * 1200L))), d);
        }
    }

    @Test void expiryRecoveryRequeuesOnlyWorkWithoutAnIntent() {
        var p = noRead();
        var active = expected(Action.NO_CHANGE, Reason.LEASE_STILL_ACTIVE);
        assertEquals(active, p.recover(READY, LEASE, LEASE.until().minusMillis(1)));
        assertEquals(active, p.recover(sending(1), LEASE, LEASE.until().minusMillis(1)));
        var requeue = expected(Action.REQUEUE_UNSTARTED, Reason.UNSTARTED_LEASE_EXPIRED);
        assertEquals(requeue, p.recover(READY, LEASE, LEASE.until()));
        assertEquals(requeue, p.recover(new Delivery(TARGET, PROOF, Phase.RETRY, 1, null), LEASE, LEASE.until()));
        var hold = expected(Action.NEEDS_REVIEW, Reason.IN_FLIGHT_LEASE_LOST);
        assertEquals(hold, p.recover(sending(1), LEASE, LEASE.until()));
        assertEquals(hold, p.recover(sending(1), null, LEASE.until()));
        assertEquals(hold, p.recover(sending(1), ParentLease.initial(OTHER_PARENT, LEASE.until()), LEASE.until()));
        assertEquals(expected(Action.NO_CHANGE, Reason.NOT_UNSTARTED),
                p.beforeIntent(sending(1), STATION, LEASE, PARENT, NOW));
    }

    @ParameterizedTest
    @EnumSource(value = Phase.class, names = {"NEEDS_REVIEW", "SENT", "SKIPPED"})
    void terminalStatesCannotBeRearmedByLateResultsOrNewGrants(Phase phase) {
        var p = noRead();
        var closed = new Delivery(TARGET, PROOF, phase, 1, null);
        assertEquals(expected(Action.NO_CHANGE, Reason.NOT_UNSTARTED),
                p.beforeIntent(closed, STATION, LEASE, PARENT, NOW));
        assertEquals(expected(Action.NO_CHANGE, Reason.NOT_SENDING), p.finish(closed, LEASE, attempt(1),
                new Receipt(attempt(1), Outcome.VERIFIED_DELIVERED), NOW));
        assertEquals(expected(Action.NO_CHANGE, Reason.NOT_UNSTARTED), p.recover(closed, LEASE, LEASE.until()));
    }
}
