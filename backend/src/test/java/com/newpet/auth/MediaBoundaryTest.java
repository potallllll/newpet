package com.newpet.auth;

import static com.newpet.media.ServicePhotoCapability.*;
import static org.junit.jupiter.api.Assertions.*;
import static com.newpet.auth.MediaBoundaryFixture.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.newpet.core.Fault;
import com.newpet.media.MediaIntentInput;
import com.newpet.media.ServicePhotoAccess;
import com.newpet.web.MediaRoutes;
import com.newpet.web.ProblemAdvice;
import com.newpet.web.RequestIdFilter;
import java.net.URI;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.context.annotation.ClassPathScanningCandidateComponentProvider;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.bind.annotation.RestController;

/**
 * Runs the actual Spring MVC routing, Problem advice, RequestId filter and Sessions logic;
 * no port listener, JDBC/Redis connection, signing, file upload or external client.
 */
class MediaBoundaryTest {
    private static final String ROOT = "/api/v1/media/";
    private static final String UPLOAD = ROOT + "upload-intents";
    private static final String BODY = """
            {"media_purpose":"service_photo","mime_type":"image/jpeg","size_bytes":10}
            """;
    private static final String KEY = "fixture-original-key";
    private static final String COMPLETE = "fixture-complete-key";
    private final MediaBoundaryFixture service = new MediaBoundaryFixture();
    private final MutableClock time = service.clock;
    private final Auth user = service.staff('a', "21", STORE, "61", "store_staff", APP_STAFF);
    private final Auth coworker = service.staff('b', "22", STORE, "62", "merchant_owner", APP_STAFF);
    private final Auth otherStore = service.staff('c', "23", OTHER_STORE, "63", "store_staff", APP_STAFF);
    private final Auth viewer = service.customer('d', OWNER);
    private final Auth someoneElse = service.customer('e', "34");
    private final ObjectMapper json = new ObjectMapper();
    private final MockMvc mvc = MockMvcBuilders.standaloneSetup(new TestOnlyRoutes(
            service.sessions(), new ServicePhotoAccess(service, time, URI.create("https://" + PROTECTED_HOST))))
            .setControllerAdvice(new ProblemAdvice()).addFilters(new RequestIdFilter()).build();

    @RestController
    final class TestOnlyRoutes extends MediaRoutes {
        TestOnlyRoutes(Sessions sessions, ServicePhotoAccess access) { super(sessions, access); }
    }

    @Test void noOrdinaryRuntimeOrProfileRegistersThisCapability() {
        var components = new ClassPathScanningCandidateComponentProvider(true);
        assertTrue(components.findCandidateComponents("com.newpet.media").isEmpty());
        assertTrue(components.findCandidateComponents("com.newpet.web").stream()
                .noneMatch(bean -> MediaRoutes.class.getName().equals(bean.getBeanClassName())));
        assertTrue(components.findCandidateComponents("com.newpet.auth").stream()
                .noneMatch(bean -> TestOnlyRoutes.class.getName().equals(bean.getBeanClassName())));
    }

    @Test void intentReplayKeepsOriginalIdAndDeadlineWithoutRecordingUrl() throws Exception {
        var first = response(issue(user, KEY, BODY), 201, null);
        var second = response(issue(user, KEY, """
                {"size_bytes":1e1,"mime_type":"image/jpeg","media_purpose":"service_photo"}
                """), 201, null);
        assertEquals(Set.of("media_id", "upload_url", "expires_at"), fields(first));
        assertEquals(first, second);
        assertEquals(1, service.intents.size());
        assertEquals(1, service.reservations);
        assertEquals(time.instant().plusSeconds(600).toString(), first.get("expires_at").asText());
        assertEquals(PROTECTED_HOST, URI.create(first.get("upload_url").asText()).getHost());
        assertEquals(APP_STAFF, service.intents.get(first.get("media_id").asText()).origin().appId());
        response(issue(user, KEY, BODY.replace(":10", ":11")), 409, "IDEMPOTENCY_CONFLICT");
        assertEquals(1, service.reservations);
        assertEquals(2, service.uploads);
        // Keys belong to the current store and initiator, never a global slot.
        var isolated = response(issue(coworker, KEY, BODY), 201, null);
        assertNotEquals(first.get("media_id"), isolated.get("media_id"));
    }

    @Test void uploadUsesEnabledRegistryAppNotAnAssertedHeaderOrDisplayContext() throws Exception {
        var result = response(mvc.perform(auth(post(UPLOAD), user).header("Idempotency-Key", KEY)
                .header("X-AppID", APP_STAFF_OTHER).contentType(MediaType.APPLICATION_JSON).content(BODY)),
                201, null);
        var intent = service.intents.get(result.get("media_id").asText());
        assertEquals(APP_STAFF, intent.origin().appId());
        assertEquals(STORE, intent.origin().store());
        assertEquals("21", intent.origin().user());
        var unassigned = service.unassignedStaff('j');
        response(issue(unassigned, KEY, BODY), 403, "ACTION_FORBIDDEN");
        response(issue(viewer, KEY, BODY), 403, "ACTION_FORBIDDEN");
        assertEquals(1, service.reservations);
    }

    @ParameterizedTest
    @ValueSource(strings = {"{}", "null", "[]", """
            {"media_purpose":"service_photo","mime_type":"image/jpeg"}
            """, """
            {"media_purpose":"service_photo","mime_type":"image/jpeg","size_bytes":null}
            """, """
            {"media_purpose":"SERVICE_PHOTO","mime_type":"image/jpeg","size_bytes":1}
            """, """
            {"media_purpose":"service_photo","mime_type":"image/gif","size_bytes":1}
            """, """
            {"media_purpose":"service_photo","mime_type":"image/jpeg","size_bytes":"10"}
            """, """
            {"media_purpose":"service_photo","mime_type":"image/jpeg","size_bytes":10.0000000000000001}
            """, """
            {"media_purpose":"service_photo","mime_type":"image/jpeg","size_bytes":0}
            """, """
            {"media_purpose":"service_photo","mime_type":"image/jpeg","size_bytes":2147483648}
            """, """
            {"media_purpose":"service_photo","mime_type":"image/jpeg","size_bytes":10,"store_id":"12"}
            """, """
            {"media_purpose":"service_photo","mime_type":"image/jpeg","size_bytes":5,"size_bytes":10}
            """, """
            {"media_purpose":"service_photo","mime_type":"image/jpeg","size_bytes":10} null
            """, """
            {"media_purpose":"store_front","mime_type":"image/png","size_bytes":3145729}
            """, """
            {"media_purpose":"business_license","mime_type":"image/webp","size_bytes":1024}
            """, """
            {"media_purpose":"business_license","mime_type":"image/png","size_bytes":10485761}
            """})
    void malformedIntentFailsBeforeMediaDependencies(String raw) throws Exception {
        response(issue(user, KEY, raw), 400, "INVALID_REQUEST");
        assertEquals(0, service.subjectReads);
    }

    @ParameterizedTest
    @ValueSource(strings = {"owner_pet", "boarding_care", "boarding_health", "intake_document",
            "store_front", "business_license", "product_image"})
    void remainingPurposesStayClosed(String purpose) throws Exception {
        response(issue(user, KEY, BODY.replace("service_photo", purpose)), 503, "DEPENDENCY_UNAVAILABLE");
        assertEquals(0, service.subjectReads);
    }

    @Test void badTransportAndMultiplicityDoNotBecomeEmptyOrFirstValue() throws Exception {
        response(mvc.perform(auth(post(UPLOAD), user).header("Idempotency-Key", KEY)
                .contentType(MediaType.TEXT_PLAIN).content(BODY)), 400, "INVALID_REQUEST");
        response(mvc.perform(auth(post(UPLOAD), user).header("Idempotency-Key", KEY)
                .contentType(MediaType.APPLICATION_JSON).content(" ".repeat(4097) + BODY)), 400, "INVALID_REQUEST");
        response(mvc.perform(auth(post(UPLOAD), user).header("Idempotency-Key", KEY, COMPLETE)
                .contentType(MediaType.APPLICATION_JSON).content(BODY)), 400, "INVALID_REQUEST");
        response(mvc.perform(auth(post(UPLOAD).queryParam("appid", APP_STAFF_OTHER), user)
                .header("Idempotency-Key", KEY).contentType(MediaType.APPLICATION_JSON).content(BODY)),
                400, "INVALID_REQUEST");
        response(mvc.perform(auth(post(UPLOAD), user).contentType(MediaType.APPLICATION_JSON).content(BODY)),
                400, "INVALID_REQUEST");
        response(issue(user, "short", BODY), 400, "INVALID_REQUEST");
        assertEquals(0, service.subjectReads);
    }

    @Test void realSessionChecksUseNoRenewalAndPreserveStatus() throws Exception {
        response(mvc.perform(get(downloadPath(ASSET))), 401, "AUTH_REQUIRED");
        response(mvc.perform(get(downloadPath(ASSET)).header("Authorization", "Bearer malformed")), 401, "AUTH_REQUIRED");
        response(mvc.perform(get(downloadPath(ASSET)).header("Authorization", user.header())
                .header("X-Miniapp-Client", "customer")), 403, "APP_AUDIENCE_MISMATCH");
        service.revoked.add(user.ref());
        response(issue(user, KEY, BODY), 401, "SESSION_REVOKED");
        service.members.remove(coworker.user());
        response(issue(coworker, KEY, BODY), 401, "SESSION_REVOKED");
        assertEquals(0, service.subjectReads);
        assertTrue(service.dbSessionReads >= 3);
    }

    @Test void staleOrMismatchedAuthorityCannotReachReserve() throws Exception {
        service.subjectOverride = Optional.of(service.subjects.get(otherStore.ref()));
        response(issue(user, KEY, BODY), 401, "SESSION_REVOKED");
        service.subjectOverride = Optional.empty();
        response(issue(user, KEY, BODY), 401, "SESSION_REVOKED");
        assertEquals(0, service.reservations);
    }

    @Test void pendingExpireAtExactDeadlineEvenForOriginalKey() throws Exception {
        var id = response(issue(user, KEY, BODY), 201, null).get("media_id").asText();
        time.advance(600);
        response(issue(user, KEY, BODY), 409, "STATE_CONFLICT");
        response(finish(user, id, COMPLETE), 409, "STATE_CONFLICT");
        assertEquals(1, service.uploads);
        assertEquals(0, service.commits);
    }

    @Test void completionReplaysOriginalAckWithoutAnotherWriteEvenAfterUploadWindow() throws Exception {
        var id = response(issue(user, KEY, BODY), 201, null).get("media_id").asText();
        var verified = response(finish(user, id, COMPLETE), 200, null);
        assertEquals(Set.of("acknowledged"), fields(verified));
        assertTrue(verified.get("acknowledged").booleanValue());
        time.advance(601);
        assertEquals(verified, response(finish(user, id, COMPLETE), 200, null));
        response(finish(user, id, "fixture-new-complete-key"), 409, "STATE_CONFLICT");
        assertEquals(1, service.commits);
        assertEquals(1, service.verifications);
        assertEquals(0, service.downloads);
        service.revoked.add(user.ref());
        response(finish(user, id, COMPLETE), 401, "SESSION_REVOKED");
        assertEquals(1, service.commits);
    }

    @ParameterizedTest @ValueSource(strings = {"{}", "null", " ", "[]"})
    void completeHasNoBodyEvenWhenJsonIsNullOrBlank(String body) throws Exception {
        response(mvc.perform(auth(post(completePath(ASSET)), user).header("Idempotency-Key", COMPLETE)
                .contentType(MediaType.APPLICATION_JSON).content(body)), 400, "INVALID_REQUEST");
        assertEquals(0, service.subjectReads);
    }

    @Test void completionRequiresOriginalActiveOwnerStoreAndAppWithSameShaped404() throws Exception {
        var id = response(issue(user, KEY, BODY), 201, null).get("media_id").asText();
        var sameUserOtherApp = service.staff('f', user.user(), STORE, user.staff(), "store_staff", APP_STAFF_OTHER);
        var missing = response(finish(user, "9876", COMPLETE), 404, "NOT_FOUND");
        for (Auth identity : List.of(coworker, otherStore, sameUserOtherApp, viewer)) {
            assertEquals(missing, response(finish(identity, id, COMPLETE), 404, "NOT_FOUND"));
        }
        var original = service.intents.get(id);
        service.intents.put(id, new Intent(id, original.origin(), original.input(), original.issuedAt(), State.REVOKED));
        assertEquals(missing, response(finish(user, id, COMPLETE), 404, "NOT_FOUND"));
        assertEquals(0, service.commits);
        assertEquals(0, service.verifications);
    }

    @Test void mismatchedOrUnverifiedCompletionReceiptNeverBecomesAck() throws Exception {
        var id = response(issue(user, KEY, BODY), 201, null).get("media_id").asText();
        var pending = service.intents.get(id);
        var verified = new Intent(id, pending.origin(), pending.input(), pending.issuedAt(), State.VERIFIED);
        var at = time.instant();
        for (var proof : List.of(
                new Verification("", "b".repeat(64), MediaIntentInput.Mime.JPEG, 10, at, true, true),
                new Verification("v1", "b".repeat(64), MediaIntentInput.Mime.PNG, 10, at, true, true),
                new Verification("v1", "b".repeat(64), MediaIntentInput.Mime.JPEG, 9, at, true, true),
                new Verification("v1", "not-a-digest", MediaIntentInput.Mime.JPEG, 10, at, true, true),
                new Verification("v1", "b".repeat(64), MediaIntentInput.Mime.JPEG, 10, at, false, true),
                new Verification("v1", "b".repeat(64), MediaIntentInput.Mime.JPEG, 10, at, true, false))) {
            service.completionOverride = new Completion(verified, proof);
            response(finish(user, id, COMPLETE), 503, "DEPENDENCY_UNAVAILABLE");
        }
        service.completionOverride = new Completion(new Intent("52", verified.origin(), verified.input(), at,
                State.VERIFIED), service.evidence(verified));
        response(finish(user, id, COMPLETE), 503, "DEPENDENCY_UNAVAILABLE");
        assertEquals(0, service.commits);
    }

    @ParameterizedTest @ValueSource(strings = {"image/jpeg", "image/png"})
    void bothPilotImageTypesConfirmAndReadAtTheReaderMaximum(String type) throws Exception {
        var id = response(issue(user, KEY, imageInput(type, 10 * 1024 * 1024)), 201, null)
                .get("media_id").asText();
        assertTrue(response(finish(user, id, COMPLETE), 200, null).get("acknowledged").asBoolean());
        service.attachCompletedInFixture(id);
        response(read(coworker, id), 200, null);
        response(read(viewer, id), 200, null);
        assertEquals(1, service.verifications);
        assertEquals(1, service.commits);
        assertEquals(2, service.downloads);
    }

    @ParameterizedTest
    @CsvSource({"image/webp,10", "image/jpeg,2", "image/png,7",
            "image/jpeg,10485761", "image/png,10485761", "image/webp,2147483647"})
    void validGenericDeclarationCanOnlyRemainAnIncompatibleDraft(String type, int bytes) throws Exception {
        var id = response(issue(user, KEY, imageInput(type, bytes)), 201, null).get("media_id").asText();
        response(finish(coworker, id, COMPLETE), 404, "NOT_FOUND");
        response(finish(user, id, COMPLETE), 422, "BUSINESS_RULE_VIOLATION");
        response(finish(user, id, COMPLETE), 422, "BUSINESS_RULE_VIOLATION");
        assertEquals(State.PENDING, service.intents.get(id).state());
        response(read(viewer, id), 404, "NOT_FOUND");
        assertEquals(0, service.verifications);
        assertEquals(0, service.commits);
        assertEquals(0, service.downloads);
    }

    @ParameterizedTest
    @CsvSource({"WEBP,10", "JPEG,10485761", "PNG,10485761", "JPEG,2", "PNG,7"})
    void inconsistentAttachedVerificationStillCannotIssueAPilotLink(MediaIntentInput.Mime mime, int bytes)
            throws Exception {
        service.seedReportedPhoto(user, mime, bytes);
        var missing = response(read(viewer, "9999"), 404, "NOT_FOUND");
        assertEquals(missing, response(read(viewer, ASSET), 404, "NOT_FOUND"));
        assertEquals(missing, response(read(coworker, ASSET), 404, "NOT_FOUND"));
        assertEquals(0, service.downloads);
    }

    private static String imageInput(String mime, int bytes) {
        return """
                {"media_purpose":"service_photo","mime_type":"%s","size_bytes":%d}
                """.formatted(mime, bytes);
    }

    @Test void currentSameStoreOrOwnOriginalOrderReturnsOnlyUrlAndDeadline() throws Exception {
        service.seedPhoto(user);
        for (Auth auth : List.of(user, coworker, viewer)) {
            var download = response(read(auth, ASSET), 200, null);
            assertEquals(Set.of("download_url", "expires_at"), fields(download));
            assertEquals(PROTECTED_HOST, URI.create(download.get("download_url").asText()).getHost());
            assertEquals(time.instant().plusSeconds(60).toString(), download.get("expires_at").asText());
            assertEquals(auth.ref(), service.lastViewer.session());
        }
        assertEquals(3, service.downloads);
        assertEquals(0, service.commits);
    }

    @Test void invisibleCrossOwnerStoreMissingOrWrongSlotIndistinguishable() throws Exception {
        var p = service.seedPhoto(user);
        var missing = response(read(user, "9999"), 404, "NOT_FOUND");
        assertEquals(missing, response(read(otherStore, ASSET), 404, "NOT_FOUND"));
        // Even a customer's current staff assignment cannot authorize this customer audience.
        service.staff('k', someoneElse.user(), STORE, "64", "store_staff", APP_STAFF);
        assertEquals(missing, response(read(someoneElse, ASSET), 404, "NOT_FOUND"));
        var a = p.attachment();
        for (var invalid : List.of(
                new Attachment(a.attachmentId(), a.store(), a.mediaId(), a.resourceKind(), a.serviceId(), a.slot(), false),
                new Attachment(a.attachmentId(), a.store(), "55", a.resourceKind(), a.serviceId(), a.slot(), true),
                new Attachment(a.attachmentId(), a.store(), a.mediaId(), a.resourceKind(), "82", a.slot(), true),
                new Attachment(a.attachmentId(), a.store(), a.mediaId(), "boarding_stay", a.serviceId(), a.slot(), true),
                new Attachment(a.attachmentId(), OTHER_STORE, a.mediaId(), a.resourceKind(), a.serviceId(), a.slot(), true),
                new Attachment(a.attachmentId(), a.store(), a.mediaId(), a.resourceKind(), a.serviceId(),
                        new Slot(Group.EARS, Side.BEFORE), true))) {
            service.photo = new Photo(p.asset(), p.evidence(), invalid, p.original());
            assertEquals(missing, response(read(user, ASSET), 404, "NOT_FOUND"));
        }
        service.photo = withOriginal(p, OWNER, OWNER, false, "50", ServiceState.COMPLETED, 1);
        assertEquals(missing, response(read(viewer, ASSET), 404, "NOT_FOUND"));
        service.photo = withOriginal(p, OWNER, "34", true, "50", ServiceState.COMPLETED, 1);
        assertEquals(missing, response(read(viewer, ASSET), 404, "NOT_FOUND"));
        service.photo = withOriginal(p, OWNER, OWNER, true, "51", ServiceState.COMPLETED, 1);
        assertEquals(missing, response(read(viewer, ASSET), 404, "NOT_FOUND"));
        assertEquals(0, service.downloads);
    }

    @Test void newlyDetachedRevokedOrPendingMediaLosesFurtherReadGrants() throws Exception {
        var p = service.seedPhoto(user);
        response(read(viewer, ASSET), 200, null);
        for (State state : List.of(State.PENDING, State.REVOKED)) {
            var original = p.asset();
            service.photo = new Photo(new Intent(ASSET, original.origin(), original.input(), original.issuedAt(), state),
                    p.evidence(), p.attachment(), p.original());
            response(read(viewer, ASSET), 404, "NOT_FOUND");
        }
        service.photo = new Photo(p.asset(), null, p.attachment(), p.original());
        response(read(viewer, ASSET), 404, "NOT_FOUND");
        var a = p.attachment();
        service.photo = new Photo(p.asset(), p.evidence(),
                new Attachment(a.attachmentId(), a.store(), a.mediaId(), a.resourceKind(), a.serviceId(),
                        a.slot(), false), p.original());
        response(read(viewer, ASSET), 404, "NOT_FOUND");
        assertEquals(1, service.downloads);
    }

    @Test void customerScopeFollowsInterruptedCancelledAndReopenedVisibility() throws Exception {
        var p = service.seedPhoto(user);
        for (ServiceState state : List.of(ServiceState.NOT_STARTED, ServiceState.CANCELLED, ServiceState.INTERRUPTED)) {
            service.photo = withOriginal(p, OWNER, OWNER, true, ASSET, state, 0);
            response(read(viewer, ASSET), 404, "NOT_FOUND");
        }
        service.photo = withOriginal(p, OWNER, OWNER, true, ASSET, ServiceState.IN_PROGRESS, 0);
        response(read(viewer, ASSET), 200, null);
        service.photo = withOriginal(p, OWNER, OWNER, true, ASSET, ServiceState.IN_PROGRESS, 1);
        response(read(viewer, ASSET), 404, "NOT_FOUND"); // formerly completed: hides the old after
        response(read(user, ASSET), 200, null); // retain the original staff view
        var o = service.photo.original();
        var a = p.attachment();
        var before = new Slot(Group.SKIN, Side.BEFORE);
        service.photo = new Photo(p.asset(), p.evidence(),
                new Attachment(a.attachmentId(), a.store(), ASSET, a.resourceKind(), SERVICE, before, true),
                new Original(o.store(), SERVICE, o.orderId(), o.petId(), before, ASSET, OWNER, OWNER, true,
                        ServiceState.IN_PROGRESS, 1));
        response(read(viewer, ASSET), 200, null);
        assertEquals(3, service.downloads);
    }

    @Test void lateOrInvalidCapabilityAndUnsupportedHttpFormsFailClosed() throws Exception {
        service.seedPhoto(user);
        response(mvc.perform(auth(head(downloadPath(ASSET)), viewer)), 405, "INVALID_REQUEST");
        response(mvc.perform(auth(get(downloadPath(ASSET)).queryParam("store_id", STORE), viewer)), 400,
                "INVALID_REQUEST");
        response(mvc.perform(auth(get(downloadPath(ASSET)).content("null"), viewer)), 400, "INVALID_REQUEST");
        response(read(viewer, "x".repeat(192)), 400, "INVALID_REQUEST");
        response(read(viewer, "0" + ASSET), 404, "NOT_FOUND");
        assertEquals(0, service.downloads);
        service.linkOverride = new Link(URI.create("http://media-fixture.invalid/cap"), time.instant().plusSeconds(60));
        response(read(viewer, ASSET), 503, "DEPENDENCY_UNAVAILABLE");
        service.linkOverride = new Link(URI.create("https://media-fixture.invalid/cap"), time.instant().plusSeconds(61));
        response(read(viewer, ASSET), 503, "DEPENDENCY_UNAVAILABLE");
        service.linkOverride = new Link(URI.create("https://objects-fixture.invalid/not-a-gateway"),
                time.instant().plusSeconds(60));
        response(read(viewer, ASSET), 503, "DEPENDENCY_UNAVAILABLE");
        service.linkOverride = new Link(URI.create("https://media-fixture.invalid:8443/cap"),
                time.instant().plusSeconds(60));
        response(read(viewer, ASSET), 503, "DEPENDENCY_UNAVAILABLE");
        service.linkOverride = null;
        var subject = service.subjects.get(viewer.ref());
        service.subjects.put(viewer.ref(), new Subject(subject.session(), subject.appId(), subject.audience(),
                subject.user(), null, null, time.instant().plusSeconds(5)));
        assertEquals(time.instant().plusSeconds(5).toString(),
                response(read(viewer, ASSET), 200, null).get("expires_at").asText());
    }

    @Test void signedEndpointNeverEchoesDependencyDetailsOrSecrets() throws Exception {
        service.seedPhoto(user);
        service.issuerError = new Fault(503, "DEPENDENCY_UNAVAILABLE", "private gateway diagnostics");
        response(read(viewer, ASSET), 503, "DEPENDENCY_UNAVAILABLE");
        service.issuerError = new Fault(429, "TOO_MANY_REQUESTS", "private limiter details");
        var capped = read(viewer, ASSET);
        response(capped, 429, "TOO_MANY_REQUESTS");
        assertEquals("60", capped.andReturn().getResponse().getHeader("Retry-After"));
    }

    private static Photo withOriginal(Photo p, String orderUser, String petUser, boolean bound,
                                      String slotMedia, ServiceState s, long revision) {
        var o = p.original();
        return new Photo(p.asset(), p.evidence(), p.attachment(), new Original(o.store(), o.serviceId(),
                o.orderId(), o.petId(), o.slot(), slotMedia, orderUser, petUser, bound, s, revision));
    }

    private ResultActions issue(Auth user, String key, String body) throws Exception {
        return mvc.perform(auth(post(UPLOAD), user).header("Idempotency-Key", key)
                .contentType(MediaType.APPLICATION_JSON).content(body));
    }

    private ResultActions finish(Auth user, String id, String key) throws Exception {
        return mvc.perform(auth(post(completePath(id)), user).header("Idempotency-Key", key));
    }

    private ResultActions read(Auth user, String id) throws Exception {
        return mvc.perform(auth(get(downloadPath(id)), user));
    }

    private static MockHttpServletRequestBuilder auth(MockHttpServletRequestBuilder req, Auth auth) {
        return req.header("Authorization", auth.header()).header("X-Miniapp-Client", auth.audience());
    }

    private static String completePath(String id) { return ROOT + id + "/complete"; }
    private static String downloadPath(String id) { return ROOT + id + "/download"; }

    private JsonNode response(ResultActions result, int status, String code) throws Exception {
        var http = result.andReturn().getResponse();
        assertEquals(status, http.getStatus(), http.getContentAsString());
        assertEquals("no-store", http.getHeader("Cache-Control"));
        var parsed = json.readTree(http.getContentAsString());
        assertNotNull(http.getHeader("X-Request-ID"));
        assertEquals(http.getHeader("X-Request-ID"), parsed.get("request_id").asText());
        if (code == null) {
            assertEquals("application/json", http.getContentType());
            assertEquals(Set.of("data", "request_id"), fields(parsed));
            return parsed.get("data");
        }
        assertEquals("application/problem+json", http.getContentType());
        assertEquals("about:blank", parsed.get("type").asText());
        assertEquals(status, parsed.get("status").asInt());
        assertEquals(code, parsed.get("code").asText());
        assertEquals(Set.of("type", "title", "status", "code", "request_id"), fields(parsed));
        return json.createObjectNode().put("type", parsed.get("type").asText())
                .put("title", parsed.get("title").asText()).put("status", status).put("code", code);
    }

    private static Set<String> fields(JsonNode data) {
        Set<String> names = new HashSet<>();
        data.fieldNames().forEachRemaining(names::add);
        return names;
    }

}
