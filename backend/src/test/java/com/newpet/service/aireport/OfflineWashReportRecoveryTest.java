package com.newpet.service.aireport;

import static com.newpet.service.aireport.OfflineWashReportJournal.*;
import static com.newpet.service.aireport.WashReportState.*;
import static com.newpet.service.aireport.WashReportWorkflow.*;
import static java.nio.file.StandardOpenOption.*;
import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.file.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class OfflineWashReportRecoveryTest {
    @TempDir Path tmp;
    static final Subject ORDER = new Subject("12", "7301", "41");
    static final Subject OTHER = new Subject("15", "7301", "41");
    static final Grant GRANT = new Grant("fixture-grant", "fixture-earned");
    static final Input INPUT = new Input("fixture-input", "fixture-consent");
    static final Instant NOW = Instant.parse("2026-12-10T00:00:00Z");
    static final UUID ACTION = id(1), REQUEST = id(9);
    static final HandoffFence LEASE = new HandoffFence(id(123), NOW.plusSeconds(10));
    static final String CONTENT = "Synthetic coat observation";
    static UUID id(int n) { return new UUID(0, n); }
    static Authority proof(Subject s, Check grant, String version) {
        return new Authority(new Proof<>(s, s, Check.VERIFIED, version),
                new Proof<>(s, GRANT, grant, version), new Proof<>(s, INPUT, Check.VERIFIED, version));
    }
    static Authority valid(Subject s) { return proof(s, Check.VERIFIED, "v1"); }
    static OfflineWashReportRecovery service(OfflineWashReportJournal j, Instant now) {
        return new OfflineWashReportRecovery(j, OfflineWashReportRecoveryTest::valid, Clock.fixed(now, ZoneOffset.UTC));
    }
    static StartIntent start(UUID action, UUID request, UUID retry) {
        return new StartIntent(ORDER, Trigger.EXPLICIT_CUSTOMER, action, request, retry);
    }
    static Attempt attempt() { return new Attempt(ORDER, 1, REQUEST, ACTION, GRANT, INPUT); }
    static Observation result(Attempt a, Result result) {
        return new Observation(a, Source.ORIGINAL_REQUEST_LOOKUP, null, result,
                result == Result.UNKNOWN ? null : "fixture-terminal", result == Result.SUCCESS ? CONTENT : null);
    }
    static Entry entry(OfflineWashReportJournal j) throws IOException {
        return j.transact(s -> new Change<>(null, s.orders().get(ORDER.orderId())));
    }
    static void queueAndFence(OfflineWashReportJournal j) throws IOException {
        var online = service(j, NOW);
        assertEquals(Optional.of(REQUEST), online.start(start(ACTION, REQUEST, null)));
        assertTrue(online.fenceFirstHandoff(ORDER, LEASE));
    }
    @Test void onlyOriginalLookupAfterExpiryAndNoResendEvenIfWorkerDiedBeforeSending() throws Exception {
        Path dir = tmp.resolve("restart");
        var j = createFresh(dir); queueAndFence(j);
        var before = service(reopen(dir), LEASE.expiresAt().minusNanos(1));
        assertFalse(before.recover(ORDER, key -> { throw new AssertionError("lease still active"); }));
        var restarted = service(reopen(dir), LEASE.expiresAt());
        assertFalse(restarted.fenceFirstHandoff(ORDER, new HandoffFence(id(122), NOW.plusSeconds(90))));
        assertThrows(IOException.class, () -> restarted.recover(ORDER, key -> {
            assertEquals(REQUEST, key); throw new IOException("synthetic lookup timeout");
        }));
        assertEquals(Phase.NEEDS_REVIEW, entry(reopen(dir)).state().phase());
        assertNull(entry(j).syntheticDebitRequest());
        assertEquals(Optional.of(REQUEST), restarted.start(start(ACTION, id(49), null)));
        assertEquals(Optional.empty(), restarted.start(start(id(51), id(39), REQUEST)));
        assertFalse(restarted.recover(ORDER, key -> result(attempt(), Result.UNKNOWN)));
        assertEquals(VisibleStatus.generating, restarted.view(ORDER).orElseThrow().status());
        assertEquals(VisibleStatus.not_requested, restarted.view(OTHER).orElseThrow().status());
    }
    @Test void unsentQueueCanBeDiscoveredAndFencedOnceButAReadNeverSends() throws Exception {
        var path = tmp.resolve("unsent"); var j = createFresh(path);
        var first = service(j, NOW);
        assertEquals(Optional.of(REQUEST), first.start(start(ACTION, REQUEST, null)));
        var second = service(reopen(path), NOW);
        var next = second.pendingAfter(null, 1);
        assertEquals(List.of(new OfflineWashReportRecovery.Pending(ORDER, OfflineWashReportRecovery.Work.FIRST_HANDOFF_AVAILABLE)), next);
        assertEquals(List.of(), second.pendingAfter(ORDER.orderId(), 1));
        assertThrows(IllegalArgumentException.class, () -> second.pendingAfter("bad", 0));
        assertFalse(second.recover(ORDER, key -> { throw new AssertionError("never look up an unsent request"); }));
        assertTrue(second.fenceFirstHandoff(ORDER, LEASE));
        assertFalse(first.fenceFirstHandoff(ORDER, LEASE));
        assertEquals(List.of(), second.pendingAfter(null, 10));
        var obs = new Observation(attempt(), Source.FENCED_HANDOFF, LEASE.leaseId(), Result.SUCCESS, "fixture-receipt", CONTENT);
        assertTrue(second.observeLive(ORDER, obs)); assertFalse(first.observeLive(ORDER, obs));
        assertEquals(REQUEST, entry(j).syntheticDebitRequest());
        assertTrue(second.pendingAfter(null, 10).isEmpty());
    }
    @Test void forgedOrMismatchedTerminalAndRevocationCannotPublish() throws Exception {
        var j = createFresh(tmp.resolve("guard")); queueAndFence(j);
        var service = service(j, LEASE.expiresAt());
        var wrong = new Attempt(OTHER, 1, REQUEST, ACTION, GRANT, INPUT);
        assertFalse(service.recover(ORDER, key -> result(wrong, Result.SUCCESS)));
        assertFalse(service.recover(ORDER, key -> new Observation(attempt(), Source.FENCED_HANDOFF,
                LEASE.leaseId(), Result.SUCCESS, "wrong-source", CONTENT)));
        var unverified = new OfflineWashReportRecovery(j, who -> proof(who, Check.UNVERIFIED, "x"), Clock.fixed(NOW, ZoneOffset.UTC));
        assertFalse(unverified.recover(ORDER, key -> { throw new AssertionError("unexpected lookup"); }));
        var revoked = new OfflineWashReportRecovery(j, who -> proof(who, Check.REVOKED, "v2"),
                Clock.fixed(LEASE.expiresAt(), ZoneOffset.UTC));
        assertFalse(revoked.recover(ORDER, key -> result(attempt(), Result.SUCCESS)));
        assertFalse(service.recover(ORDER, key -> result(attempt(), Result.SUCCESS)));
        assertEquals(Phase.REVOKED_AFTER_HANDOFF, entry(j).state().phase());
        assertNull(entry(j).syntheticDebitRequest());
    }
    @Test void confirmedFailureAllowsAnExplicitNewAttemptButStaleIdentitiesNeverRecycle() throws Exception {
        var j = createFresh(tmp.resolve("retry")); queueAndFence(j);
        var service = service(j, LEASE.expiresAt());
        assertTrue(service.recover(ORDER, key -> result(attempt(), Result.FINAL_NO_COMPLETION)));
        assertEquals(Phase.FAILED, entry(j).state().phase());
        assertEquals(Optional.of(REQUEST), service.start(start(ACTION, id(66), REQUEST)));
        assertEquals(Optional.empty(), service.start(start(id(2), id(10), null)));
        assertEquals(Optional.empty(), service.start(start(id(2), REQUEST, REQUEST)));
        assertEquals(Optional.of(id(10)), service.start(start(id(2), id(10), REQUEST)));
        assertEquals(Optional.of(REQUEST), service.start(start(ACTION, id(200), null)));
        assertEquals(2, entry(j).actions().size()); assertEquals(id(10), entry(j).state().attempt().requestId());
        assertNull(entry(j).syntheticDebitRequest());
        var other = new StartIntent(new Subject("12", "7302", "41"), Trigger.EXPLICIT_CUSTOMER, id(8), id(75), null);
        assertEquals(Optional.empty(), service.start(other)); // same synthetic grant cannot fund another order
        assertEquals(Optional.empty(), service.start(new StartIntent(OTHER, Trigger.EXPLICIT_CUSTOMER, ACTION, REQUEST, null)));
    }
    @Test void staleAuthorityOrLeaseAtCommitRefusesEffect() throws Exception {
        var j = createFresh(tmp.resolve("race"));
        var online = service(j, NOW);
        assertEquals(Optional.of(REQUEST), online.start(start(ACTION, REQUEST, null)));
        var count = new AtomicInteger();
        var changing = new OfflineWashReportRecovery(j, s -> proof(s, Check.VERIFIED, "v"+count.incrementAndGet()),
                Clock.fixed(NOW, ZoneOffset.UTC));
        assertFalse(changing.fenceFirstHandoff(ORDER, LEASE));
        Clock expiresDuringCommit = new Clock() {
            boolean first = true;
            public ZoneId getZone() { return ZoneOffset.UTC; }
            public Clock withZone(ZoneId z) { return Clock.fixed(LEASE.expiresAt(), z); }
            public Instant instant() { if (first) { first = false; return NOW; } return LEASE.expiresAt(); }
        };
        var expiring = new OfflineWashReportRecovery(j, OfflineWashReportRecoveryTest::valid, expiresDuringCommit);
        assertFalse(expiring.fenceFirstHandoff(ORDER, LEASE));
        assertEquals(Phase.QUEUED, entry(j).state().phase());
    }
    @Test void missingOrCorruptJournalNeverRecreatesWork() throws Exception {
        var path = tmp.resolve("corrupt");
        assertThrows(IOException.class, () -> reopen(path));
        var j = createFresh(path); queueAndFence(j);
        assertThrows(FileAlreadyExistsException.class, () -> createFresh(path));
        var data = path.resolve("reports.bin"); var bytes = Files.readAllBytes(data);
        bytes[bytes.length - 1] ^= 0x10; Files.write(data, bytes);
        assertThrows(IOException.class, () -> reopen(path));
        assertThrows(IOException.class, () -> service(j, NOW).fenceFirstHandoff(ORDER, LEASE));
        Files.delete(data);
        assertThrows(IOException.class, () -> reopen(path));
        assertThrows(FileAlreadyExistsException.class, () -> createFresh(path));
        assertFalse(Files.exists(data));
    }

    /** First child simulates a hard process stop after simulated acceptance, before recording any receipt. */
    public static class Child {
        public static void main(String[] args) throws Exception {
            String mode = args[0];
            Path path = Path.of(args[1]), dir = path.resolve("store");
            Files.writeString(path.resolve("pid-"+mode), Long.toString(ProcessHandle.current().pid()), CREATE_NEW);
            if (mode.equals("lost")) {
                var j = createFresh(dir); queueAndFence(j);
                Files.writeString(path.resolve("fake-handoffs"), REQUEST.toString()+System.lineSeparator(), CREATE_NEW);
                Runtime.getRuntime().halt(37);
                return;
            }
            var j = reopen(dir); var svc = service(j, LEASE.expiresAt());
            if (mode.equals("inspect")) {
                assertEquals(VisibleStatus.ready, svc.view(ORDER).orElseThrow().status());
                assertEquals(CONTENT, svc.view(ORDER).orElseThrow().content());
                assertEquals(REQUEST, entry(j).syntheticDebitRequest());
                assertFalse(svc.recover(ORDER, key -> { throw new AssertionError("terminal report queried again"); }));
                return;
            }
            assertFalse(svc.fenceFirstHandoff(ORDER, LEASE));
            var candidates = svc.pendingAfter(null, 5);
            assertEquals(List.of(new OfflineWashReportRecovery.Pending(ORDER, OfflineWashReportRecovery.Work.CHECK_ORIGINAL_ONLY)), candidates);
            boolean changed = svc.recover(candidates.getFirst().subject(), key -> {
                assertEquals(REQUEST, key);
                Files.writeString(path.resolve("lookup-"+mode), key.toString(), CREATE_NEW);
                if (mode.equals("unknown")) return result(attempt(), Result.UNKNOWN);
                // Both independent JVMs have read the same pending generation before either returns success.
                String peer = mode.equals("a") ? "b" : "a";
                long until = System.nanoTime() + TimeUnit.SECONDS.toNanos(15);
                while (!Files.exists(path.resolve("lookup-"+peer))) {
                    if (System.nanoTime() > until) throw new IOException("other worker timed out");
                    try { Thread.sleep(20); } catch (InterruptedException e) { Thread.currentThread().interrupt(); throw new IOException(e); }
                }
                return result(attempt(), Result.SUCCESS);
            });
            Files.writeString(path.resolve("won-"+mode), Boolean.toString(changed), CREATE_NEW);
        }
    }
    private Process child(String mode) throws IOException {
        String java = Path.of(System.getProperty("java.home"), "bin", "java").toString();
        return new ProcessBuilder(java, "-cp", System.getProperty("surefire.test.class.path", System.getProperty("java.class.path")),
                Child.class.getName(), mode, tmp.toString()).redirectErrorStream(true)
                .redirectOutput(tmp.resolve("log-"+mode).toFile()).start();
    }
    private void await(Process process, String mode, int exit) throws Exception {
        try {
            assertTrue(process.waitFor(40, TimeUnit.SECONDS), "child timeout: "+mode);
            assertEquals(exit, process.exitValue(), () -> {
                try { return Files.readString(tmp.resolve("log-"+mode)); } catch (IOException e) { return e.toString(); }
            });
        } finally { if (process.isAlive()) process.destroyForcibly(); }
    }
    @Test void separateJvmsReconcileConcurrentTerminalResultsWithoutResendingOrDoubleConsumption() throws Exception {
        await(child("lost"), "lost", 37);
        await(child("unknown"), "unknown", 0);
        assertEquals(Phase.NEEDS_REVIEW, entry(reopen(tmp.resolve("store"))).state().phase());
        assertNull(entry(reopen(tmp.resolve("store"))).syntheticDebitRequest());
        var a = child("a"); var b = child("b");
        try { await(a, "a", 0); await(b, "b", 0); }
        finally { if (a.isAlive()) a.destroyForcibly(); if (b.isAlive()) b.destroyForcibly(); }
        await(child("inspect"), "inspect", 0);
        assertEquals(List.of(REQUEST.toString()), Files.readAllLines(tmp.resolve("fake-handoffs")));
        assertEquals("false", Files.readString(tmp.resolve("won-unknown")));
        assertEquals(Set.of("true","false"), new HashSet<>(List.of(Files.readString(tmp.resolve("won-a")),Files.readString(tmp.resolve("won-b")))));
        for (String stage : List.of("unknown","a","b")) assertEquals(REQUEST.toString(), Files.readString(tmp.resolve("lookup-"+stage)));
        var pids = new HashSet<String>();
        for (String mode : List.of("lost", "unknown", "a", "b", "inspect")) pids.add(Files.readString(tmp.resolve("pid-"+mode)));
        assertEquals(5, pids.size());
        assertEquals(4, entry(reopen(tmp.resolve("store"))).state().revision()); // queued -> fenced -> review -> ready
    }
}
