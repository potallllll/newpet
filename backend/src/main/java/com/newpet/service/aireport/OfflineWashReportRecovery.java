package com.newpet.service.aireport;

import static com.newpet.service.aireport.OfflineWashReportJournal.*;
import static com.newpet.service.aireport.WashReportState.*;
import static com.newpet.service.aireport.WashReportWorkflow.*;

import java.io.IOException;
import java.time.Clock;
import java.util.*;
import java.util.function.Function;

/** Explicitly isolated coordinator; no bean, HTTP handler, scheduler, external I/O or real grant ledger. */
final class OfflineWashReportRecovery {
    private final OfflineWashReportJournal journal;
    private final Function<Subject, Authority> proofs;
    private final Clock clock;
    private final WashReportWorkflow flow = new WashReportWorkflow(true);

    OfflineWashReportRecovery(OfflineWashReportJournal journal, Function<Subject, Authority> proofs, Clock clock) {
        this.journal = Objects.requireNonNull(journal);
        this.proofs = Objects.requireNonNull(proofs);
        this.clock = Objects.requireNonNull(clock);
    }
    /** Probing the original request is the only capability passed into the restart entry point. */
    interface OriginalLookup { Observation lookup(UUID originalRequestId) throws IOException; }

    enum Work { FIRST_HANDOFF_AVAILABLE, CHECK_ORIGINAL_ONLY }
    record Pending(Subject subject, Work work) {}
    /** Internal local worker inventory: stable positive numeric order ids, exclusive cursor and bounded projection. */
    List<Pending> pendingAfter(String afterOrderId, int limit) throws IOException {
        if (limit < 1 || limit > 100 || (afterOrderId != null && !afterOrderId.matches("[1-9][0-9]{0,19}")))
            throw new IllegalArgumentException("Invalid local worker page");
        Comparator<String> ids = Comparator.comparingInt(String::length).thenComparing(Comparator.naturalOrder());
        return journal.transact(s -> {
            var now = clock.instant();
            return no(s.orders().entrySet().stream()
                    .filter(row -> afterOrderId == null || ids.compare(row.getKey(), afterOrderId) > 0)
                    .sorted(Map.Entry.comparingByKey(ids)).map(row -> row.getValue().state())
                    .filter(st -> switch (st.phase()) {
                        case QUEUED, NEEDS_REVIEW, REVOKED_AFTER_HANDOFF -> true;
                        case HANDOFF_FENCED -> !st.fence().activeAt(now);
                        default -> false;
                    }).limit(limit)
                    .map(st -> new Pending(st.attempt().subject(), st.phase() == Phase.QUEUED
                            ? Work.FIRST_HANDOFF_AVAILABLE : Work.CHECK_ORIGINAL_ONLY)).toList());
        });
    }

    private Optional<WashReportState> status(Subject subject) throws IOException {
        return journal.transact(s -> new Change<>(null, Optional.ofNullable(state(s, subject))));
    }
    Optional<View> view(Subject subject) throws IOException {
        return journal.transact(s -> {
            var authority = proofs.apply(subject);
            return no(flow.view(subject, state(s, subject), authority == null ? null : authority.originalOrder()));
        });
    }
    Optional<UUID> start(StartIntent intent) throws IOException {
        return journal.transact(s -> {
            Subject subject = intent.subject();
            var current = state(s, subject);
            Authority guard = proofs.apply(subject);
            if (guard == null || intent.trigger() != Trigger.EXPLICIT_CUSTOMER ||
                    !guard.verified(subject, guard.qualification().binding(), guard.inputUse().binding()))
                return no(Optional.<UUID>empty());
            for (Entry entry : s.orders().values()) {
                Attempt original = entry.state().attempt();
                for (Action recorded : entry.actions()) {
                    if (recorded.customerActionId().equals(intent.actionId())) {
                        boolean mine = original.subject().equals(subject) &&
                                guard.verified(subject, original.grant(), original.input());
                        // Replay returns the recorded request, never a newly supplied id or handoff permit.
                        return no(mine ? Optional.of(recorded.requestId()) : Optional.<UUID>empty());
                    }
                    if (recorded.requestId().equals(intent.requestId())) return no(Optional.<UUID>empty());
                }
                if (!original.subject().equals(subject) && (original.subject().orderId().equals(subject.orderId()) ||
                        original.grant().ledgerGrantRef().equals(guard.qualification().binding().ledgerGrantRef())))
                    return no(Optional.<UUID>empty());
            }
            var planned = flow.start(current, intent, guard);
            if (planned.isEmpty()) return no(Optional.<UUID>empty());
            Snapshot next = apply(s, planned.get());
            return new Change<>(next, next == null ? Optional.<UUID>empty() : Optional.of(intent.requestId()));
        });
    }
    boolean fenceFirstHandoff(Subject subject, HandoffFence lease) throws IOException {
        return decide(subject, (state, authority) -> flow.fenceFirstHandoff(state, authority, lease, clock.instant()))
                .filter(e -> e == Effect.FIRST_HANDOFF_PERMIT).isPresent();
    }
    boolean observeLive(Subject subject, Observation response) throws IOException {
        if (response == null || response.source() != Source.FENCED_HANDOFF) return false;
        return decide(subject, (current, authority) -> flow.observe(current, response, authority, clock.instant())).isPresent();
    }
    boolean recover(Subject subject, OriginalLookup lookup) throws IOException {
        Objects.requireNonNull(lookup);
        decide(subject, flow::recordRevocation);
        decide(subject, (current, authority) -> flow.recoverAfterRestart(current, clock.instant()));
        var current = status(subject).orElse(null);
        if (current == null || (current.phase() != Phase.NEEDS_REVIEW && current.phase() != Phase.REVOKED_AFTER_HANDOFF))
            return false;
        // No store lock across the lookup. If it times out, the durable original remains eligible for lookup only.
        // This read-only adapter never accepts private media or generates a new request id.
        var auth = proofs.apply(subject);
        var original = current.attempt();
        if (auth == null || (!auth.verified(subject, original.grant(), original.input()) && !auth.revoked(original)))
            return false;
        var observed = lookup.lookup(original.requestId());
        if (observed == null || observed.source() != Source.ORIGINAL_REQUEST_LOOKUP || observed.handoffLeaseId() != null)
            return false;
        return decide(subject, (latest, authority) -> !current.equals(latest) ? Optional.empty()
                : flow.observe(latest, observed, authority, clock.instant())).isPresent();
    }

    private interface Decision { Optional<Transition> make(WashReportState current, Authority authority); }
    private Optional<Effect> decide(Subject subject, Decision plan) throws IOException {
        return journal.transact(s -> {
            WashReportState current = state(s, subject);
            if (current == null) return no(Optional.empty());
            var decision = plan.make(current, proofs.apply(subject));
            if (decision.isEmpty()) return no(Optional.empty());
            Transition t = decision.get();
            Snapshot next = apply(s, t);
            return new Change<>(next, next == null ? Optional.empty() : Optional.of(t.effect()));
        });
    }
    private Snapshot apply(Snapshot snapshot, Transition t) {
        Attempt attempt = t.after().attempt();
        Subject subject = attempt.subject();
        Entry old = snapshot.orders().get(subject.orderId());
        if (!Objects.equals(old == null ? null : old.state(), t.before())) return null;
        if (t.authorityGuard() != null && !t.authorityGuard().equals(proofs.apply(subject))) return null;
        var fence = t.effect() == Effect.FIRST_HANDOFF_PERMIT ? t.after().fence() : old == null ? null : old.state().fence();
        if (t.leaseGuard() != null && !t.leaseGuard().permits(fence, clock.instant())) return null;
        var history = new ArrayList<>(old == null ? List.<Action>of() : old.actions());
        if (old == null || !old.state().attempt().equals(attempt))
            history.add(new Action(attempt.customerActionId(), attempt.requestId()));
        UUID debit = old == null ? null : old.syntheticDebitRequest();
        if (t.effect() == Effect.ATOMIC_PUBLISH_AND_CONSUME) {
            if (debit != null) return null;
            debit = attempt.requestId();
        }
        Map<String, Entry> all = new HashMap<>(snapshot.orders());
        all.put(subject.orderId(), new Entry(t.after(), history, debit));
        return new Snapshot(snapshot.version(), all);
    }
    private static WashReportState state(Snapshot snapshot, Subject subject) {
        var entry = snapshot.orders().get(subject.orderId());
        return entry != null && entry.state().attempt().subject().equals(subject) ? entry.state() : null;
    }
    private static <T> Change<T> no(T result) { return new Change<>(null, result); }
}
