package com.newpet.service.aireport;

import static com.newpet.service.aireport.WashReportState.*;
import static com.newpet.service.aireport.WashReportWorkflow.*;
import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.EnumSource;
import org.junit.jupiter.params.provider.ValueSource;

class WashReportWorkflowTest {
    private static final Subject ORDER = new Subject("41", "701", "8001");
    private static final Subject OTHER_STORE = new Subject("42", "701", "8001");
    private static final Subject OTHER_ORDER = new Subject("41", "702", "8001");
    private static final Subject OTHER_USER = new Subject("41", "701", "8002");
    private static final Grant GRANT = new Grant("synthetic-entitlement", "synthetic-issuance");
    private static final Input INPUT = new Input("synthetic-snapshot", "synthetic-input-consent");
    private static final Instant NOW = Instant.parse("2026-12-14T05:00:00Z");
    private static final HandoffFence LEASE = new HandoffFence(uuid(41), NOW.plusSeconds(30));
    private static final String CONTENT = "Synthetic coat observation, not a medical diagnosis";
    private static final Authority CURRENT = authority(ORDER, Check.VERIFIED, "version-1");

    private final WashReportWorkflow flow = new WashReportWorkflow(true);

    private static UUID uuid(long syntheticId) {
        return new UUID(0, syntheticId);
    }

    private static <T> Proof<T> proof(Subject on, T of, Check check, String version) {
        return new Proof<>(on, of, check, version);
    }

    private static Authority authority(Subject grantOwner, Check grantCheck, String version) {
        return new Authority(proof(ORDER, ORDER, Check.VERIFIED, version),
                proof(grantOwner, GRANT, grantCheck, version), proof(ORDER, INPUT, Check.VERIFIED, version));
    }

    private static StartIntent start(long number, UUID prior) {
        return new StartIntent(ORDER, Trigger.EXPLICIT_CUSTOMER, uuid(number), uuid(10 + number), prior);
    }

    private WashReportState queued() {
        return flow.start(null, start(1, null), CURRENT).orElseThrow().after();
    }

    private WashReportState fenced() {
        return flow.fenceFirstHandoff(queued(), CURRENT, LEASE, NOW).orElseThrow().after();
    }

    private View view(WashReportState snapshot) {
        return flow.view(ORDER, snapshot, CURRENT.originalOrder()).orElseThrow();
    }

    private static Observation live(WashReportState from, Result result, String evidence, String content) {
        return new Observation(from.attempt(), Source.FENCED_HANDOFF, from.fence().leaseId(), result, evidence, content);
    }

    private static Observation lookup(WashReportState from, Result result, String evidence, String content) {
        return new Observation(from.attempt(), Source.ORIGINAL_REQUEST_LOOKUP, null, result, evidence, content);
    }

    @Test void disabledCannotMutateRecoverOrExposeEvenKnownContent() {
        var off = new WashReportWorkflow();
        var snapshot = fenced();
        var report = flow.observe(snapshot, live(snapshot, Result.SUCCESS, "receipt", CONTENT), CURRENT, NOW).orElseThrow().after();
        assertTrue(off.view(ORDER, report, CURRENT.originalOrder()).isEmpty());
        assertTrue(off.start(null, start(1, null), CURRENT).isEmpty());
        assertTrue(off.fenceFirstHandoff(queued(), CURRENT, LEASE, NOW).isEmpty());
        assertTrue(off.recoverAfterRestart(snapshot, LEASE.expiresAt()).isEmpty());
        assertTrue(off.recordRevocation(snapshot, authority(ORDER, Check.REVOKED, "version-2")).isEmpty());
        assertTrue(off.observe(snapshot, live(snapshot, Result.SUCCESS, "receipt", CONTENT), CURRENT, NOW).isEmpty());
    }

    @ParameterizedTest
    @EnumSource(value = Trigger.class, names = {"BACKGROUND", "REPLAY"})
    void readAndBackgroundNeverSubmit(Trigger trigger) {
        assertEquals(new View(ORDER.orderId(), VisibleStatus.not_requested, null), view(null));
        assertTrue(flow.start(null, new StartIntent(ORDER, trigger, uuid(1), uuid(11), null), CURRENT).isEmpty());
        assertTrue(flow.recoverAfterRestart(queued(), LEASE.expiresAt()).isEmpty());
        assertTrue(flow.start(null, start(1, null), null).isEmpty());
        assertTrue(flow.start(null, start(1, uuid(999)), CURRENT).isEmpty());
    }

    @Test void proofsAreIndependentlyBoundToOriginalCustomerStoreOrderGrantAndInput() {
        for (var wrong : new Subject[]{OTHER_STORE, OTHER_ORDER, OTHER_USER}) {
            assertTrue(flow.start(null, start(1, null), authority(wrong, Check.VERIFIED, "other-version")).isEmpty());
            var wrongInput = new Authority(CURRENT.originalOrder(), CURRENT.qualification(),
                    proof(wrong, INPUT, Check.VERIFIED, "other-version"));
            assertTrue(flow.start(null, start(1, null), wrongInput).isEmpty());
            var wrongOrder = new Authority(proof(wrong, wrong, Check.VERIFIED, "other-version"),
                    CURRENT.qualification(), CURRENT.inputUse());
            assertTrue(flow.start(null, start(1, null), wrongOrder).isEmpty());
        }
        assertTrue(flow.start(null, start(1, null), authority(ORDER, Check.UNVERIFIED, "unverified")).isEmpty());
        assertTrue(flow.start(null, start(1, null), authority(ORDER, Check.REVOKED, "revoked")).isEmpty());
        var differentMaterial = new Authority(CURRENT.originalOrder(), CURRENT.qualification(),
                proof(ORDER, new Input("different-snapshot", "different-consent"), Check.VERIFIED, "version-2"));
        assertTrue(flow.fenceFirstHandoff(queued(), differentMaterial, LEASE, NOW).isEmpty());
    }

    @Test void exactLeaseBoundaryAndWorkerTokenRejectLateOrForeignWrites() {
        assertTrue(flow.fenceFirstHandoff(queued(), CURRENT, LEASE, LEASE.expiresAt()).isEmpty());
        var snapshot = fenced();
        assertTrue(flow.recoverAfterRestart(snapshot, LEASE.expiresAt().minusNanos(1)).isEmpty());
        var result = live(snapshot, Result.SUCCESS, "receipt", CONTENT);
        assertTrue(flow.observe(snapshot, result, CURRENT, LEASE.expiresAt()).isEmpty());
        var wrongLease = new Observation(snapshot.attempt(), Source.FENCED_HANDOFF, uuid(500), Result.SUCCESS, "receipt", CONTENT);
        assertTrue(flow.observe(snapshot, wrongLease, CURRENT, NOW).isEmpty());
        // An independent lookup cannot overtake a handoff still owned by its active lease.
        assertTrue(flow.observe(snapshot, lookup(snapshot, Result.SUCCESS, "receipt", CONTENT), CURRENT, NOW).isEmpty());
        assertEquals(Phase.NEEDS_REVIEW, flow.recoverAfterRestart(snapshot, LEASE.expiresAt()).orElseThrow().after().phase());
    }

    @Test void durableRoundTripAndFreshWorkerDoNotResendOrConsumeUnknown() throws Exception {
        var db = new SimulatedAtomicStore();
        db.commit(flow.start(null, start(1, null), CURRENT).orElseThrow());
        db.commit(flow.fenceFirstHandoff(db.snapshot, CURRENT, LEASE, NOW).orElseThrow());
        assertEquals(1, db.handoffs);
        var wire = new ObjectMapper().registerModule(new JavaTimeModule());
        var old = db.snapshot;
        db.snapshot = wire.readValue(wire.writeValueAsBytes(old), WashReportState.class);
        assertEquals(old, db.snapshot);
        var newWorker = new WashReportWorkflow(true);
        db.now = LEASE.expiresAt();
        db.commit(newWorker.recoverAfterRestart(db.snapshot, db.now).orElseThrow());
        assertEquals(new View(ORDER.orderId(), VisibleStatus.generating, null), view(db.snapshot));
        assertTrue(newWorker.recoverAfterRestart(db.snapshot, db.now).isEmpty());
        assertTrue(newWorker.fenceFirstHandoff(db.snapshot, CURRENT, LEASE, db.now).isEmpty());
        assertTrue(newWorker.start(db.snapshot, start(2, db.snapshot.attempt().requestId()), CURRENT).isEmpty());
        assertTrue(newWorker.observe(db.snapshot, live(old, Result.SUCCESS, "late", CONTENT), CURRENT, db.now).isEmpty());
        assertTrue(newWorker.observe(db.snapshot, db.provider.lookup(old.attempt().requestId()), CURRENT, db.now).isEmpty());
        assertThrows(IllegalArgumentException.class, () -> db.provider.lookup(uuid(1000)));
        assertEquals(1, db.handoffs);
        assertEquals(0, db.deductions);
        assertEquals(old.attempt().requestId(), db.snapshot.attempt().requestId());
        db.provider.knownOriginalOutcome = Result.SUCCESS;
        assertTrue(db.commit(newWorker.observe(db.snapshot, db.provider.lookup(old.attempt().requestId()), CURRENT, db.now)
                .orElseThrow()));
        assertEquals(1, db.handoffs);
        assertEquals(1, db.deductions);
        assertEquals(CONTENT, view(db.snapshot).content());
    }

    @Test void publishedResultIsImmutableAndRequiresIndependentReadRights() {
        var active = fenced();
        var move = flow.observe(active, live(active, Result.SUCCESS, "first-proof", CONTENT), CURRENT, NOW).orElseThrow();
        var ready = move.after();
        assertEquals(Effect.ATOMIC_PUBLISH_AND_CONSUME, move.effect());
        assertEquals(CURRENT, move.authorityGuard());
        assertEquals(new LeaseGuard(LEASE, LeaseStatus.ACTIVE), move.leaseGuard());
        assertEquals(new View(ORDER.orderId(), VisibleStatus.ready, CONTENT), view(ready));
        assertTrue(flow.start(ready, start(2, null), CURRENT).isEmpty());
        assertTrue(flow.observe(ready, live(active, Result.SUCCESS, "second-proof", "overwrite"), CURRENT, NOW).isEmpty());
        assertTrue(flow.recoverAfterRestart(ready, LEASE.expiresAt()).isEmpty());
        assertTrue(flow.view(ORDER, ready, proof(ORDER, ORDER, Check.REVOKED, "version-after-revocation")).isEmpty());
        assertTrue(flow.view(OTHER_USER, ready, proof(OTHER_USER, OTHER_USER, Check.VERIFIED, "version-1")).isEmpty());
        assertTrue(flow.view(OTHER_STORE, ready, proof(OTHER_STORE, OTHER_STORE, Check.VERIFIED, "version-1")).isEmpty());
    }

    @Test void matchingExplicitRevocationBlocksFirstHandoffAndCannotBeOverriddenByRecovery() {
        var prior = queued();
        var revoked = authority(ORDER, Check.REVOKED, "version-2");
        var transition = flow.fenceFirstHandoff(prior, revoked, LEASE, NOW).orElseThrow();
        assertEquals(Phase.REVOKED_BEFORE_HANDOFF, transition.after().phase());
        assertEquals(Effect.NONE, transition.effect());
        assertNull(transition.after().fence());
        assertTrue(flow.fenceFirstHandoff(transition.after(), CURRENT, LEASE, NOW).isEmpty());
        assertTrue(flow.recoverAfterRestart(transition.after(), LEASE.expiresAt()).isEmpty());
    }

    @Test void revocationAfterHandoffNoPublishEvenIfEarlierSuccessOrLaterRestoredEligibility() {
        var active = fenced();
        var revoked = authority(ORDER, Check.REVOKED, "version-2");
        var held = flow.observe(active, live(active, Result.SUCCESS, "receipt", CONTENT), revoked, NOW).orElseThrow();
        assertEquals(Phase.REVOKED_AFTER_HANDOFF, held.after().phase());
        assertEquals(Effect.NONE, held.effect());
        assertEquals(new View(ORDER.orderId(), VisibleStatus.generating, null), view(held.after()));
        assertTrue(flow.observe(held.after(), lookup(active, Result.SUCCESS, "same-receipt", CONTENT), CURRENT, NOW).isEmpty());
        assertTrue(flow.start(held.after(), start(2, active.attempt().requestId()), CURRENT).isEmpty());
        var closed = flow.observe(held.after(), lookup(active, Result.FINAL_NO_COMPLETION, "verified-no-execution", null), revoked, NOW)
                .orElseThrow();
        assertEquals(Effect.NONE, closed.effect()); // no automatic release or charge
        assertEquals(Phase.FAILED, closed.after().phase());
        assertTrue(flow.start(closed.after(), start(2, active.attempt().requestId()), revoked).isEmpty());
    }

    @Test void provenFailureCanOnlyRetrySameGrantInputsAndNewExplicitActionBoundToThatAttempt() {
        var first = fenced();
        var failed = flow.observe(first, live(first, Result.FINAL_NO_COMPLETION, "proof-not-accepted", null), null, NOW)
                .orElseThrow().after();
        assertEquals(new View(ORDER.orderId(), VisibleStatus.failed, null), view(failed));
        assertTrue(flow.start(failed, start(1, first.attempt().requestId()), CURRENT).isEmpty());
        assertTrue(flow.start(failed, start(2, null), CURRENT).isEmpty());
        assertTrue(flow.start(failed, start(2, uuid(999)), CURRENT).isEmpty());
        var changedGrant = new Authority(CURRENT.originalOrder(),
                proof(ORDER, new Grant("other-grant", "other-issuance"), Check.VERIFIED, "version-2"), CURRENT.inputUse());
        assertTrue(flow.start(failed, start(2, first.attempt().requestId()), changedGrant).isEmpty());
        var retry = flow.start(failed, start(2, first.attempt().requestId()), CURRENT).orElseThrow();
        assertEquals(2, retry.after().attempt().number());
        assertNotEquals(first.attempt().requestId(), retry.after().attempt().requestId());
        assertEquals(first.attempt().grant(), retry.after().attempt().grant());
        var second = flow.fenceFirstHandoff(retry.after(), CURRENT, new HandoffFence(uuid(42), NOW.plusSeconds(30)), NOW)
                .orElseThrow().after();
        assertTrue(flow.observe(second, live(first, Result.SUCCESS, "first-late", CONTENT), CURRENT, NOW).isEmpty());
        var success = flow.observe(second, live(second, Result.SUCCESS, "second-ok", CONTENT), CURRENT, NOW).orElseThrow();
        assertEquals(Effect.ATOMIC_PUBLISH_AND_CONSUME, success.effect());
        assertEquals(VisibleStatus.ready, view(success.after()).status());
    }

    @ParameterizedTest
    @ValueSource(strings = {"UNBOUND", "UNKNOWN", "NO_EVIDENCE", "BLANK", "OVERSIZE", "WRONG_GRANT", "UNKNOWN_GRANT"})
    void unverifiedOrInvalidInputCannotBecomeTerminalOrBeCharged(String kind) {
        var active = fenced();
        var authority = CURRENT;
        var observation = switch (kind) {
            case "UNBOUND" -> new Observation(new Attempt(OTHER_STORE, 1, active.attempt().requestId(),
                    active.attempt().customerActionId(), GRANT, INPUT), Source.FENCED_HANDOFF,
                    LEASE.leaseId(), Result.FINAL_NO_COMPLETION, "foreign-proof", null);
            case "UNKNOWN" -> live(active, Result.UNKNOWN, null, null);
            case "NO_EVIDENCE" -> live(active, Result.FINAL_NO_COMPLETION, null, null);
            case "BLANK" -> live(active, Result.SUCCESS, "proof", "  ");
            case "OVERSIZE" -> live(active, Result.SUCCESS, "proof", "x".repeat(100_001));
            default -> live(active, Result.SUCCESS, "proof", CONTENT);
        };
        if (kind.equals("WRONG_GRANT")) authority = authority(OTHER_STORE, Check.VERIFIED, "version-2");
        if (kind.equals("UNKNOWN_GRANT")) authority = authority(ORDER, Check.UNVERIFIED, "version-2");
        var outcome = flow.observe(active, observation, authority, NOW);
        if (kind.equals("UNBOUND")) assertTrue(outcome.isEmpty());
        else {
            var hold = outcome.orElseThrow();
            assertEquals(Phase.NEEDS_REVIEW, hold.after().phase());
            assertEquals(Effect.NONE, hold.effect());
            assertNull(hold.after().terminal());
        }
    }

    @Test void twoWorkersCanPlanButOnlyMatchingCommitCanHandoffPublishAndDeduct() {
        var db = new SimulatedAtomicStore();
        var first = flow.start(null, start(1, null), CURRENT).orElseThrow();
        var parallel = flow.start(null, start(2, null), CURRENT).orElseThrow();
        assertTrue(db.commit(first));
        assertFalse(db.commit(parallel));
        var permit = flow.fenceFirstHandoff(db.snapshot, CURRENT, LEASE, NOW).orElseThrow();
        assertTrue(db.commit(permit));
        assertFalse(db.commit(permit));
        var plan = flow.observe(db.snapshot, live(db.snapshot, Result.SUCCESS, "verified", CONTENT), CURRENT, NOW).orElseThrow();
        db.now = LEASE.expiresAt();
        assertFalse(db.commit(plan)); // same token has now expired
        var expired = flow.recoverAfterRestart(db.snapshot, db.now).orElseThrow();
        db.externalLease = new HandoffFence(uuid(500), db.now.plusSeconds(30));
        assertFalse(db.commit(expired)); // the authority must still own this exact expired lease
        db.externalLease = LEASE;
        assertTrue(db.commit(expired));
        var recovered = flow.observe(db.snapshot, lookup(db.snapshot, Result.SUCCESS, "lookup-proof", CONTENT), CURRENT, db.now)
                .orElseThrow();
        assertTrue(db.commit(recovered));
        assertFalse(db.commit(recovered));
        assertEquals(1, db.handoffs);
        assertEquals(1, db.deductions);
    }

    @Test void guardedPublishRejectsRevocationBetweenPlanAndCommitAndReauthorizingCannotBypassHold() {
        var db = new SimulatedAtomicStore();
        assertTrue(db.commit(flow.start(null, start(1, null), CURRENT).orElseThrow()));
        assertTrue(db.commit(flow.fenceFirstHandoff(db.snapshot, CURRENT, LEASE, NOW).orElseThrow()));
        var planned = flow.observe(db.snapshot, live(db.snapshot, Result.SUCCESS, "ok-before-revocation", CONTENT), CURRENT, NOW)
                .orElseThrow();
        db.auth = authority(ORDER, Check.REVOKED, "version-2");
        assertFalse(db.commit(planned));
        assertTrue(db.commit(flow.recordRevocation(db.snapshot, db.auth).orElseThrow()));
        db.auth = authority(ORDER, Check.VERIFIED, "version-3");
        assertFalse(db.commit(planned));
        assertTrue(flow.observe(db.snapshot, lookup(db.snapshot, Result.SUCCESS, "verified-later", CONTENT), db.auth, NOW).isEmpty());
        assertEquals(1, db.handoffs);
        assertEquals(0, db.deductions);
        assertNull(view(db.snapshot).content());
    }

    @Test void invalidInternalSnapshotsCannotRepresentSuccessAndNonterminalContentTogether() {
        var active = fenced();
        var terminal = new Terminal("proof", CONTENT);
        assertThrows(IllegalArgumentException.class,
                () -> new WashReportState(active.attempt(), 3, Phase.NEEDS_REVIEW, LEASE, terminal));
        assertThrows(IllegalArgumentException.class,
                () -> new WashReportState(active.attempt(), 3, Phase.READY, LEASE, null));
        assertThrows(IllegalArgumentException.class,
                () -> new WashReportState(active.attempt(), 3, Phase.HANDOFF_FENCED, null, null));
        assertThrows(IllegalArgumentException.class,
                () -> new WashReportState(active.attempt(), 3, Phase.FAILED, LEASE, terminal));
    }

    // Provider behavior can change without mutating the persisted report state or issuing a second handoff.
    private static final class MutableProvider {
        Attempt original;
        Result knownOriginalOutcome = Result.UNKNOWN;

        Observation lookup(UUID requestId) {
            if (original == null || !original.requestId().equals(requestId))
                throw new IllegalArgumentException("No such synthetic request");
            return switch (knownOriginalOutcome) {
                case UNKNOWN -> new Observation(original, Source.ORIGINAL_REQUEST_LOOKUP, null, Result.UNKNOWN, null, null);
                case SUCCESS -> new Observation(original, Source.ORIGINAL_REQUEST_LOOKUP, null, Result.SUCCESS, "verified-original", CONTENT);
                case FINAL_NO_COMPLETION -> new Observation(original, Source.ORIGINAL_REQUEST_LOOKUP, null,
                        Result.FINAL_NO_COMPLETION, "verified-no-completion", null);
            };
        }
    }

    // Executable in-memory specification of an adapter's obligations, not a real ledger/transaction.
    private static final class SimulatedAtomicStore {
        WashReportState snapshot;
        final MutableProvider provider = new MutableProvider();
        Authority auth = CURRENT;
        Instant now = NOW;
        HandoffFence externalLease = LEASE;
        int handoffs;
        int deductions;

        boolean commit(Transition move) {
            if (!Objects.equals(snapshot, move.before())) return false;
            if (move.authorityGuard() != null && !auth.equals(move.authorityGuard())) return false;
            if (move.leaseGuard() != null && !move.leaseGuard().permits(externalLease, now)) return false;
            snapshot = move.after();
            if (move.effect() == Effect.FIRST_HANDOFF_PERMIT) {
                assertEquals(new LeaseGuard(move.after().fence(), LeaseStatus.ACTIVE), move.leaseGuard());
                provider.original = snapshot.attempt();
                handoffs++;
            }
            if (move.effect() == Effect.ATOMIC_PUBLISH_AND_CONSUME) deductions++;
            return true;
        }
    }
}
