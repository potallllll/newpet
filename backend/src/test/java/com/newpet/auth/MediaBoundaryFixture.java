package com.newpet.auth;

import static com.newpet.media.ServicePhotoCapability.*;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.mock;

import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.media.MediaIntentInput;
import com.newpet.media.ServicePhotoCapability;
import java.net.URI;
import java.time.*;
import java.util.*;
import org.springframework.mock.env.MockEnvironment;

/** Inert session, metadata and capability facts only; no socket or data service. */
final class MediaBoundaryFixture implements ServicePhotoCapability {
    static final String APP_STAFF = "wx0000000000000001";
    static final String APP_CUSTOMER = "wx0000000000000002";
    static final String APP_STAFF_OTHER = "wx0000000000000003";
    static final String STORE = "11", OTHER_STORE = "12", OWNER = "33";
    static final String ASSET = "50", SERVICE = "81";
    static final String PROTECTED_HOST = "media-fixture.invalid";

    record Auth(String header, SessionRef ref, String audience, String user, String store, String staff) {}

    static final class MutableClock extends Clock {
        private Instant now = Instant.parse("2026-01-02T03:04:05Z");
        void advance(long seconds) { now = now.plusSeconds(seconds); }
        @Override public Instant instant() { return now; }
        @Override public ZoneId getZone() { return ZoneOffset.UTC; }
        @Override public Clock withZone(ZoneId zone) { return Clock.fixed(now, zone); }
    }

    final MutableClock clock = new MutableClock();
    final Map<SessionRef, Subject> subjects = new HashMap<>();
    final Map<String, Map<String, Object>> members = new HashMap<>();
    final Set<SessionRef> revoked = new HashSet<>();
    final Map<String, Intent> intents = new HashMap<>();
    final Map<ScopeKey, String> reserved = new HashMap<>();
    final Map<String, SavedAck> completed = new HashMap<>();
    Optional<Subject> subjectOverride;
    int dbSessionReads, subjectReads, reservations, uploads, commits, verifications, downloads;
    Subject lastViewer;
    Photo photo;
    Link linkOverride;
    Completion completionOverride;
    Fault issuerError;

    private record ScopeKey(Origin origin, String key) {}
    private record SavedAck(String key, Completion ack) {}

    Auth staff(char token, String user, String store, String staff, String role, String app) {
        members.put(user, Data.map("staff", staff, "store", store, "role", role, "staff_gen", 1L,
                "store_gen", 1L, "staff_display_name", "synthetic staff", "row_version", "1"));
        return login(token, user, "staff", store, staff, app);
    }

    Auth customer(char token, String user) { return login(token, user, "customer", null, null, APP_CUSTOMER); }
    Auth unassignedStaff(char token) { return login(token, "39", "staff", null, null, APP_STAFF); }

    private Auth login(char character, String user, String audience, String store, String staff, String app) {
        var token = String.valueOf(character).repeat(43);
        var reference = new SessionRef(HexFormat.of().formatHex(Secrets.digest(token)));
        subjects.put(reference, new Subject(reference, app, audience, user, store, staff,
                clock.instant().plus(Duration.ofHours(2))));
        return new Auth("Bearer " + token, reference, audience, user, store, staff);
    }

    Sessions sessions() {
        var config = new MockEnvironment()
                .withProperty("newpet.auth.mock-auth-enabled", "false")
                .withProperty("NEWPET_AUTH_KEY", Base64.getEncoder().encodeToString(new byte[32]))
                .withProperty("NEWPET_SESSION_EPOCH", Base64.getEncoder().encodeToString(new byte[16]));
        var db = mock(Data.class, invocation -> {
            assertEquals("rows", invocation.getMethod().getName(), "no session renewal or write");
            var sql = invocation.<String>getArgument(0);
            assertTrue(sql.endsWith(" FOR SHARE"), "real Sessions must use a no-renewal shared read");
            if (sql.contains("FROM auth_miniapp_session t JOIN platform_user u")
                    && sql.contains("JOIN auth_wechat_app app ON app.appid=t.appid AND app.enabled")
                    && sql.contains("t.revoked_at IS NULL")) {
                dbSessionReads++;
                var tokenHash = invocation.<byte[]>getArgument(1);
                var ref = new SessionRef(HexFormat.of().formatHex(tokenHash));
                var session = subjects.get(ref);
                if (session == null || revoked.contains(ref) || !clock.instant().isBefore(session.validUntil()))
                    return List.of();
                return List.of(Data.map("uid", session.user(), "has_verified_mobile", 1, "app_audience", session.audience(),
                        "store", session.store(), "staff", session.staff(), "staff_gen", 1L, "store_gen", 1L));
            }
            assertTrue(sql.contains("FROM active_staff_membership m JOIN staff s")
                    && sql.contains("s.staff_status='active' AND t.store_status='active'"));
            var member = members.get(invocation.<String>getArgument(1));
            return member == null ? List.of() : List.of(member);
        });
        var restricted = mock(RestrictedSessions.class);
        org.mockito.Mockito.when(restricted.find(org.mockito.ArgumentMatchers.anyString(),
                org.mockito.ArgumentMatchers.anyBoolean(), org.mockito.ArgumentMatchers.anyBoolean())).thenReturn(null);
        return new Sessions(db, new Secrets(config), restricted);
    }

    @Override public Optional<Subject> currentSubject(SessionRef ref) {
        subjectReads++;
        if (subjectOverride != null) return subjectOverride;
        return revoked.contains(ref) ? Optional.empty() : Optional.ofNullable(subjects.get(ref));
    }

    private static Origin origin(Subject sub) {
        return new Origin(sub.store(), sub.user(), sub.staff(), sub.appId());
    }

    @Override public Intent reserve(Subject subject, MediaIntentInput input, String key) {
        var scope = new ScopeKey(origin(subject), key);
        var prior = reserved.get(scope);
        if (prior != null) {
            var current = intents.get(prior);
            if (!input.equals(current.input())) throw new Fault(409, "IDEMPOTENCY_CONFLICT");
            return current;
        }
        var id = Integer.toString(100 + ++reservations);
        var pending = new Intent(id, origin(subject), input, clock.instant(), State.PENDING);
        reserved.put(scope, id);
        intents.put(id, pending);
        return pending;
    }

    @Override public Link upload(Subject subject, Intent pending, Instant deadline) {
        assertEquals(origin(subject), pending.origin());
        uploads++;
        return new Link(URI.create("https://" + PROTECTED_HOST + "/pending/" + pending.mediaId()), deadline);
    }

    @Override public Optional<Intent> ownedIntent(Subject subject, String id) {
        // Deliberately not pre-filtered: the route policy must deny a mismatched authority result.
        return Optional.ofNullable(intents.get(id));
    }

    @Override public Completion complete(Subject subject, Intent original, String key) {
        assertEquals(origin(subject), original.origin());
        if (completionOverride != null) return completionOverride;
        var prior = completed.get(original.mediaId());
        if (prior != null) {
            if (!key.equals(prior.key())) throw new Fault(409, "STATE_CONFLICT");
            return prior.ack();
        }
        assertEquals(State.PENDING, original.state());
        verifications++;
        var verified = new Intent(original.mediaId(), original.origin(), original.input(),
                original.issuedAt(), State.VERIFIED);
        var ack = new Completion(verified, evidence(original));
        completed.put(original.mediaId(), new SavedAck(key, ack));
        intents.put(original.mediaId(), verified);
        commits++;
        return ack;
    }

    Verification evidence(Intent original) {
        return new Verification("synthetic-immutable-v1", "b".repeat(64), original.input().mime(),
                original.input().size(), clock.instant(), true, true);
    }

    Photo seedPhoto(Auth uploader) {
        return seedReportedPhoto(uploader, MediaIntentInput.Mime.JPEG, 10);
    }

    Photo seedReportedPhoto(Auth uploader, MediaIntentInput.Mime mime, int bytes) {
        var intent = new Intent(ASSET, origin(subjects.get(uploader.ref())),
                new MediaIntentInput(MediaIntentInput.Purpose.SERVICE_PHOTO, mime, bytes),
                clock.instant().minusSeconds(20), State.VERIFIED);
        // Treat this as a legacy or inconsistent source claim, with no object, bytes or scan.
        return syntheticAttachment(new Completion(intent, evidence(intent)));
    }

    Photo attachCompletedInFixture(String id) {
        return syntheticAttachment(completed.get(id).ack());
    }

    private Photo syntheticAttachment(Completion completion) {
        var intent = completion.intent();
        var slot = new Slot(Group.SKIN, Side.AFTER);
        return photo = new Photo(intent, completion.evidence(),
                new Attachment("71", STORE, intent.mediaId(), "service_record", SERVICE, slot, true),
                new Original(STORE, SERVICE, "91", "92", slot, intent.mediaId(), OWNER, OWNER, true,
                        ServiceState.COMPLETED, 1));
    }

    @Override public Optional<Photo> attachedPhoto(Subject subject, String id) {
        // Return evidence, not an authorization decision.
        return photo != null && photo.asset().mediaId().equals(id) ? Optional.of(photo) : Optional.empty();
    }

    @Override public Link download(Subject subject, Photo current, Instant deadline) {
        assertSame(photo, current);
        assertEquals(subjects.get(subject.session()), subject);
        if (issuerError != null) throw issuerError;
        downloads++;
        lastViewer = subject;
        return linkOverride != null ? linkOverride
                : new Link(URI.create("https://" + PROTECTED_HOST + "/test-download"), deadline);
    }
}
