package com.newpet.service.aireport;

import com.newpet.service.aireport.WashReportState.Attempt;
import com.newpet.service.aireport.WashReportState.Grant;
import com.newpet.service.aireport.WashReportState.HandoffFence;
import com.newpet.service.aireport.WashReportState.Input;
import com.newpet.service.aireport.WashReportState.Phase;
import com.newpet.service.aireport.WashReportState.Subject;
import com.newpet.service.aireport.WashReportState.Terminal;
import java.time.Instant;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;

/**
 * Default-off report decisions. No component registration or side effects.
 * A future adapter must apply transitions with compare-and-set and recheck the proof versions at the effect boundary.
 */
final class WashReportWorkflow {
    private final boolean enabled;

    WashReportWorkflow() {
        this(false);
    }

    // Package-internal opt-in for isolated use. There is no property, profile or route that can turn this on.
    WashReportWorkflow(boolean enabled) {
        this.enabled = enabled;
    }

    enum Check { VERIFIED, UNVERIFIED, REVOKED }

    // Supplied by authoritative adapters, never by a client body or an unverified provider response.
    record Proof<T>(Subject subject, T binding, Check check, String versionRef) {
        Proof {
            Objects.requireNonNull(subject);
            Objects.requireNonNull(binding);
            Objects.requireNonNull(check);
            WashReportState.requireRef(versionRef);
        }

        boolean matches(Subject expectedSubject, T expectedBinding, Check expectedCheck) {
            return subject.equals(expectedSubject) && binding.equals(expectedBinding) && check == expectedCheck;
        }
    }

    record Authority(Proof<Subject> originalOrder, Proof<Grant> qualification, Proof<Input> inputUse) {
        Authority {
            Objects.requireNonNull(originalOrder);
            Objects.requireNonNull(qualification);
            Objects.requireNonNull(inputUse);
        }

        boolean verified(Subject subject, Grant grant, Input input) {
            return originalOrder.matches(subject, subject, Check.VERIFIED)
                    && qualification.matches(subject, grant, Check.VERIFIED)
                    && inputUse.matches(subject, input, Check.VERIFIED);
        }

        boolean revoked(Attempt attempt) {
            var subject = attempt.subject();
            return originalOrder.matches(subject, subject, Check.REVOKED)
                    || qualification.matches(subject, attempt.grant(), Check.REVOKED)
                    || inputUse.matches(subject, attempt.input(), Check.REVOKED);
        }
    }

    enum Trigger { EXPLICIT_CUSTOMER, BACKGROUND, REPLAY }

    /** The caller first resolves durable idempotency; retryOf is a server-bound prior attempt, not a new API input. */
    record StartIntent(Subject subject, Trigger trigger, UUID actionId, UUID requestId, UUID retryOf) {
        StartIntent {
            Objects.requireNonNull(subject);
            Objects.requireNonNull(trigger);
            Objects.requireNonNull(actionId);
            Objects.requireNonNull(requestId);
        }
    }

    enum Source { FENCED_HANDOFF, ORIGINAL_REQUEST_LOOKUP }
    enum Result { UNKNOWN, FINAL_NO_COMPLETION, SUCCESS }

    /**
     * Only a trusted adapter may mark a verified terminal outcome (including checked report text).
     * Correlation to the full persisted attempt is checked again here. An unknown observation is never stored as a receipt.
     */
    record Observation(Attempt original, Source source, UUID handoffLeaseId, Result result, String evidenceRef, String reportText) {
        Observation {
            Objects.requireNonNull(original);
            Objects.requireNonNull(source);
            Objects.requireNonNull(result);
        }
    }

    enum Effect { NONE, FIRST_HANDOFF_PERMIT, ATOMIC_PUBLISH_AND_CONSUME }
    enum LeaseStatus { ACTIVE, EXPIRED }

    record LeaseGuard(HandoffFence expected, LeaseStatus status) {
        LeaseGuard {
            Objects.requireNonNull(expected);
            Objects.requireNonNull(status);
        }

        // Call with the authoritative current lease and database clock, not the worker's earlier read.
        boolean permits(HandoffFence actual, Instant now) {
            return expected.equals(actual) && now != null
                    && expected.activeAt(now) == (status == LeaseStatus.ACTIVE);
        }
    }

    /**
     * before == null means insert-if-absent. Use a non-null authorityGuard to compare proof versions
     * and a non-null leaseGuard to compare the exact lease/token and its active/expired status at commit/handoff.
     * The adapter may not use an effect if its commit loses the compare-and-set.
     * FIRST_HANDOFF_PERMIT is not durable work to send again; recovery never reissues it.
     * For ATOMIC_PUBLISH_AND_CONSUME, record report, consume exactly once against original grant and commit together.
     */
    record Transition(WashReportState before, WashReportState after, Effect effect, Authority authorityGuard,
            LeaseGuard leaseGuard) {}

    enum VisibleStatus { not_requested, generating, failed, ready }
    record View(String orderId, VisibleStatus status, String content) {}

    Optional<Transition> start(WashReportState current, StartIntent request, Authority authority) {
        if (!enabled || request == null || request.trigger() != Trigger.EXPLICIT_CUSTOMER || authority == null) return Optional.empty();
        Subject subject = request.subject();
        Grant grant = authority.qualification().binding();
        Input input = authority.inputUse().binding();
        if (!authority.verified(subject, grant, input)) return Optional.empty();
        if (current == null) {
            if (request.retryOf() != null) return Optional.empty();
        } else {
            Attempt old = current.attempt();
            if (current.phase() != Phase.FAILED || !old.subject().equals(subject)
                    || !old.requestId().equals(request.retryOf()) || old.requestId().equals(request.requestId())
                    || old.customerActionId().equals(request.actionId()) || !old.grant().equals(grant)
                    || !old.input().equals(input)) return Optional.empty();
        }
        long number = current == null ? 1 : Math.incrementExact(current.attempt().number());
        long revision = current == null ? 1 : Math.incrementExact(current.revision());
        var next = new WashReportState(new Attempt(subject, number, request.requestId(), request.actionId(), grant, input),
                revision, Phase.QUEUED, null, null);
        return Optional.of(new Transition(current, next, Effect.NONE, authority, null));
    }

    Optional<Transition> fenceFirstHandoff(WashReportState current, Authority authority, HandoffFence lease, Instant now) {
        if (!enabled || current == null || current.phase() != Phase.QUEUED || authority == null)
            return Optional.empty();
        if (authority.revoked(current.attempt())) return recordRevocation(current, authority);
        if (!verified(current, authority) || lease == null || now == null || !lease.activeAt(now))
            return Optional.empty();
        return Optional.of(new Transition(current, current.move(Phase.HANDOFF_FENCED, lease, null),
                Effect.FIRST_HANDOFF_PERMIT, authority, new LeaseGuard(lease, LeaseStatus.ACTIVE)));
    }

    Optional<Transition> recordRevocation(WashReportState current, Authority authority) {
        if (!enabled || current == null || authority == null || !authority.revoked(current.attempt()))
            return Optional.empty();
        return switch (current.phase()) {
            case QUEUED -> move(current, Phase.REVOKED_BEFORE_HANDOFF, null, Effect.NONE, authority, null);
            case HANDOFF_FENCED, NEEDS_REVIEW ->
                move(current, Phase.REVOKED_AFTER_HANDOFF, null, Effect.NONE, authority, null);
            default -> Optional.empty();
        };
    }

    Optional<Transition> recoverAfterRestart(WashReportState current, Instant now) {
        // Another process can still be working on the original lease. No recovery before its exact expiry.
        if (!enabled || current == null || current.phase() != Phase.HANDOFF_FENCED
                || now == null || current.fence().activeAt(now)) return Optional.empty();
        return move(current, Phase.NEEDS_REVIEW, null, Effect.NONE, null, new LeaseGuard(current.fence(), LeaseStatus.EXPIRED));
    }

    Optional<Transition> observe(WashReportState current, Observation observation, Authority authority, Instant now) {
        if (!enabled || current == null || observation == null || !current.attempt().equals(observation.original()))
            return Optional.empty();
        Phase phase = current.phase();
        if (phase != Phase.HANDOFF_FENCED && phase != Phase.NEEDS_REVIEW && phase != Phase.REVOKED_AFTER_HANDOFF)
            return Optional.empty();
        LeaseGuard liveGuard = null;
        if (observation.source() == Source.FENCED_HANDOFF) {
            if (phase != Phase.HANDOFF_FENCED || !current.fence().leaseId().equals(observation.handoffLeaseId())
                    || now == null || !current.fence().activeAt(now)) return Optional.empty();
            liveGuard = new LeaseGuard(current.fence(), LeaseStatus.ACTIVE);
        } else if (phase == Phase.HANDOFF_FENCED || observation.handoffLeaseId() != null) {
            return Optional.empty(); // no ambiguous mixture of observation paths
        }
        var revoked = recordRevocation(current, authority);
        if (revoked.isPresent()) return revoked; // persist this barrier before interpreting a new result
        if (WashReportState.validRef(observation.evidenceRef())) {
            if (observation.result() == Result.FINAL_NO_COMPLETION && observation.reportText() == null)
                return move(current, Phase.FAILED, new Terminal(observation.evidenceRef(), null), Effect.NONE, null, liveGuard);
            if (phase != Phase.REVOKED_AFTER_HANDOFF && observation.result() == Result.SUCCESS
                    && WashReportState.validContent(observation.reportText()) && verified(current, authority))
                return move(current, Phase.READY, new Terminal(observation.evidenceRef(), observation.reportText()),
                        Effect.ATOMIC_PUBLISH_AND_CONSUME, authority, liveGuard);
        }
        return phase == Phase.HANDOFF_FENCED
                ? move(current, Phase.NEEDS_REVIEW, null, Effect.NONE, null, liveGuard) : Optional.empty();
    }

    Optional<View> view(Subject subject, WashReportState current, Proof<Subject> readAuthority) {
        // A used grant is not evidence of current reading rights. Resolve read rights separately.
        if (!enabled || readAuthority == null || !readAuthority.matches(subject, subject, Check.VERIFIED)
                || (current != null && !current.attempt().subject().equals(subject))) return Optional.empty();
        if (current == null) return Optional.of(new View(subject.orderId(), VisibleStatus.not_requested, null));
        return switch (current.phase()) {
            case READY -> Optional.of(new View(subject.orderId(), VisibleStatus.ready, current.terminal().content()));
            case FAILED -> Optional.of(new View(subject.orderId(), VisibleStatus.failed, null));
            default -> Optional.of(new View(subject.orderId(), VisibleStatus.generating, null));
        };
    }

    private static boolean verified(WashReportState current, Authority authority) {
        Attempt attempt = current.attempt();
        return authority != null && authority.verified(attempt.subject(), attempt.grant(), attempt.input());
    }

    private static Optional<Transition> move(WashReportState current, Phase next, Terminal terminal,
            Effect effect, Authority authority, LeaseGuard lease) {
        return Optional.of(new Transition(current, current.move(next, current.fence(), terminal), effect, authority, lease));
    }
}
