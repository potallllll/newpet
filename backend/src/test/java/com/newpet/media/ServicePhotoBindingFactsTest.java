package com.newpet.media;

import static com.newpet.core.Data.map;
import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.*;

import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.media.ServicePhotoBindingFacts.OriginalKey;
import com.newpet.media.ServicePhotoBindingFacts.Scope;
import com.newpet.media.ServicePhotoCapability.Group;
import com.newpet.media.ServicePhotoCapability.Origin;
import com.newpet.media.ServicePhotoCapability.ServiceState;
import com.newpet.media.ServicePhotoCapability.SessionRef;
import com.newpet.media.ServicePhotoCapability.Side;
import com.newpet.media.ServicePhotoCapability.Slot;
import com.newpet.media.ServicePhotoCapability.Subject;
import java.time.Clock;
import java.time.DateTimeException;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Arrays;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.dao.DataAccessResourceFailureException;

/** Ordinary scope and projection fixtures; no database, HTTP, storage, or authenticity claims. */
class ServicePhotoBindingFactsTest {
    private static final Instant NOW = Instant.parse("2026-01-02T03:04:05Z");
    private static final Instant END = NOW.plusSeconds(300);
    private static final String STORE = "11", USER = "29", STAFF = "37";
    private static final String STAFF_APP = "wx0000000000000001", CUSTOMER_APP = "wx0000000000000002";
    private static final SessionRef SESSION = new SessionRef("a3".repeat(32));
    private static final String VERSION_FINGERPRINT = "b".repeat(64);
    private static final OriginalKey KEY =
            new OriginalKey(STORE, "43", "71", "83", "97", new Slot(Group.EARS, Side.BEFORE));

    private final Data db = mock(Data.class);
    private final ServicePhotoBindingFacts facts = new ServicePhotoBindingFacts(db, Clock.fixed(NOW, ZoneOffset.UTC));
    private String sql;
    private Object[] bound;
    private List<Map<String, Object>> returned;
    private DataAccessResourceFailureException failure;

    @BeforeEach
    void captureSingleRead() {
        returned = List.of(goodRow(KEY));
        when(db.rows(anyString(), any(Object[].class))).thenAnswer(invocation -> {
            sql = invocation.getArgument(0);
            bound = (Object[]) invocation.getRawArguments()[1];
            if (failure != null) throw failure;
            return returned;
        });
    }

    private static byte[] epoch() {
        byte[] nonce = new byte[16];
        Arrays.fill(nonce, (byte) 0x36);
        return nonce;
    }

    private static Scope staff() {
        return new Scope(new Actor(USER, "staff", STORE, STAFF, "store_staff", null, null),
                new Subject(SESSION, STAFF_APP, "staff", USER, STORE, STAFF, END), epoch());
    }

    private static Scope customer() {
        // A customer may have a separate staff membership. It cannot drive this query.
        return new Scope(new Actor(USER, "customer", "12", "38", "merchant_owner", null, null),
                new Subject(SESSION, CUSTOMER_APP, "customer", USER, null, null, END), epoch());
    }

    private static Map<String, Object> goodRow(OriginalKey key) {
        return map("store_id", key.store(), "service_id", key.service(), "order_id", key.order(),
                "store_pet_id", key.storePet(), "media_id", key.media(), "media_ref", key.media(),
                "comparison_group", "ears", "media_side", key.slot().side() == Side.BEFORE ? "before" : "after",
                "attachment_id", "59", "origin_user", "31", "origin_staff", "41", "origin_app", STAFF_APP,
                "object_version_fingerprint", VERSION_FINGERPRINT, "service_internal_status", "completed",
                "service_version", "2", "result_revision", "1");
    }

    @Test
    void activeSameStoreStaffGetsMetadataFromExactOriginalAndTrustedCurrentSession() {
        var binding = facts.find(staff(), KEY).orElseThrow();
        assertThat(binding.key()).isEqualTo(KEY);
        assertThat(binding.attachment()).isEqualTo("59");
        assertThat(binding.origin()).isEqualTo(new Origin(STORE, "31", "41", STAFF_APP));
        assertThat(binding.serviceVersion()).isEqualTo("2");
        assertThat(binding.versionFingerprint()).isEqualTo(VERSION_FINGERPRINT);
        assertThat(binding.serviceState()).isEqualTo(ServiceState.COMPLETED);
        assertThat(sql).startsWith("SELECT ").endsWith("LIMIT 2")
                .contains("s.token_digest=?", "s.session_epoch=?", "s.appid=?", "u.auth_version=s.auth_version",
                        "s.revoked_at IS NULL", "app.enabled", "t.store_status='active'",
                        "LEAST(s.idle_expires_at,s.hard_expires_at)=?",
                        "UTC_TIMESTAMP(3)<LEAST(s.idle_expires_at,s.hard_expires_at)",
                        "c.store_id=o.store_id AND c.customer_id=o.customer_id",
                        "p.store_id=c.store_id AND p.customer_id=c.customer_id",
                        "r.order_id", "li.order_item_id=r.order_item_id AND li.store_pet_id=r.store_pet_id",
                        "a.detached_at IS NULL", "a.resource_kind='service_record'",
                        "a.resource_slot=CAST(CONCAT(sm.comparison_group,':',sm.media_side) AS BINARY)",
                        "CAST(sm.media_ref AS BINARY)=CAST(CAST(m.private_media_id AS CHAR) AS BINARY)",
                        "m.media_purpose='service_photo'", "m.media_state='verified'", "m.revoked_at IS NULL",
                        "m.verified_at<m.upload_expires_at", "m.verified_at<=a.attached_at",
                        "uploader.platform_user_id=m.uploaded_by_user_id", "upload_app.app_audience='staff'",
                        "s.store_id=t.store_id", "s.staff_id=CAST(? AS UNSIGNED)", "active_staff_membership",
                        "current_staff.staff_session_generation=s.staff_session_generation",
                        "t.store_staff_session_generation=s.store_staff_session_generation")
                .doesNotContain("FOR UPDATE", "FOR SHARE", "object_key", "download_url", "actual_mime");
        assertThat(bound).hasSize(14);
        assertThat((byte[]) bound[0]).isEqualTo(HexFormat.of().parseHex(SESSION.tokenDigestHex()));
        assertThat(Arrays.asList(bound).subList(1, 7))
                .containsExactly("97", STORE, "43", "71", "83", "ears:before");
        assertThat((byte[]) bound[7]).isEqualTo(epoch());
        assertThat(Arrays.asList(bound).subList(8, 14))
                .containsExactly(STAFF_APP, "staff", USER, Data.utc(END), STAFF, "store_staff");
        verify(db).rows(anyString(), any(Object[].class));
        verifyNoMoreInteractions(db);
    }

    @Test
    void ownerCanSeeCurrentlyAttachedInternalRecordWithoutBeingTheUploader() {
        var scope = staff();
        var boss = new Actor(USER, "staff", STORE, STAFF, "merchant_owner", null, null);
        returned.getFirst().put("service_internal_status", "interrupted");
        var binding = facts.find(new Scope(boss, scope.subject(), epoch()), KEY).orElseThrow();
        assertThat(binding.serviceState()).isEqualTo(ServiceState.INTERRUPTED);
        assertThat(bound[13]).isEqualTo("merchant_owner");
        assertThat(binding.origin().user()).isNotEqualTo(USER);
    }

    @Test
    void customerQueryMustJoinCurrentBoundOrderCustomerAndOwnerNotStaffMembership() {
        assertThat(facts.find(customer(), KEY)).isPresent();
        assertThat(sql).contains("s.store_id IS NULL AND s.staff_id IS NULL", "c.binding_state='bound'",
                        "c.platform_user_id=s.platform_user_id", "p.owner_pet_id IS NOT NULL",
                        "p.owner_platform_user_id=s.platform_user_id", "r.result_revision=0 OR sm.media_side='before'")
                .doesNotContain("active_staff_membership");
        assertThat(bound).hasSize(12);
        assertThat(Arrays.asList(bound).subList(8, 12))
                .containsExactly(CUSTOMER_APP, "customer", USER, Data.utc(END));
    }

    @Test
    void matchingAuthorityAndEpochMustBePresentBeforeReading() {
        var staff = staff();
        for (Scope missing : Arrays.asList(null, new Scope(null, staff.subject(), epoch()),
                new Scope(staff.actor(), null, epoch()), new Scope(staff.actor(), staff.subject(), null),
                new Scope(staff.actor(), staff.subject(), new byte[15]))) {
            assertThat(facts.find(missing, KEY)).isEmpty();
        }
        var wrongActor = new Actor("30", "staff", STORE, STAFF, "store_staff", null, null);
        var wrongAudience = new Actor(USER, "customer", STORE, STAFF, "store_staff", null, null);
        var wrongStaff = new Actor(USER, "staff", STORE, "38", "store_staff", null, null);
        var inactiveRole = new Actor(USER, "staff", STORE, STAFF, "other_role", null, null);
        for (Actor mismatch : List.of(wrongActor, wrongAudience, wrongStaff, inactiveRole)) {
            assertThat(facts.find(new Scope(mismatch, staff.subject(), epoch()), KEY)).isEmpty();
        }
        var accidentalStaffContext = new Subject(SESSION, CUSTOMER_APP, "customer", USER, STORE, STAFF, END);
        assertThat(facts.find(new Scope(customer().actor(), accidentalStaffContext, epoch()), KEY)).isEmpty();
        verifyNoInteractions(db);
    }

    @Test
    void wrongStoreOrAbsentOrExpiredSessionStopsBeforeRead() {
        var valid = staff();
        var otherStore = new OriginalKey("12", KEY.service(), KEY.order(), KEY.storePet(), KEY.media(), KEY.slot());
        assertThat(facts.find(valid, otherStore)).isEmpty();
        for (Instant expires : Arrays.asList(null, NOW, NOW.minusMillis(1))) {
            var past = new Subject(SESSION, STAFF_APP, "staff", USER, STORE, STAFF, expires);
            assertThat(facts.find(new Scope(valid.actor(), past, epoch()), KEY)).isEmpty();
        }
        var badRef = new Subject(new SessionRef("fixture"), STAFF_APP, "staff", USER, STORE, STAFF, END);
        var noApp = new Subject(SESSION, null, "staff", USER, STORE, STAFF, END);
        assertThat(facts.find(new Scope(valid.actor(), badRef, epoch()), KEY)).isEmpty();
        assertThat(facts.find(new Scope(valid.actor(), noApp, epoch()), KEY)).isEmpty();
        verifyNoInteractions(db);
    }

    private static Scope expiresAt(Instant end) {
        var scope = staff();
        return new Scope(scope.actor(), new Subject(SESSION, STAFF_APP, "staff", USER, STORE, STAFF, end), epoch());
    }

    @ParameterizedTest
    @CsvSource({
            "2026-01-02T03:04:05.123Z,2026-01-02T03:04:05.124Z",
            "1000-01-01T00:00:00Z,1000-01-01T00:00:00.001Z",
            "9999-12-31T23:59:59.498Z,9999-12-31T23:59:59.499Z"})
    void exactRepresentableUtcTimesBindUnchanged(String nowText, String endText) {
        var reader = new ServicePhotoBindingFacts(db, Clock.fixed(Instant.parse(nowText), ZoneOffset.UTC));
        var end = Instant.parse(endText);
        assertThat(reader.find(expiresAt(end), KEY)).isPresent();
        assertThat(bound[11]).isEqualTo(Data.utc(end));
        verify(db).rows(anyString(), any(Object[].class));
        verifyNoMoreInteractions(db);
    }

    static Stream<Instant> notExactSqlTimes() {
        return Stream.of(Instant.MAX, Instant.MIN, Instant.parse("0999-12-31T23:59:59.999Z"),
                Instant.parse("9999-12-31T23:59:59.500Z"), END.plusNanos(1), END.minusNanos(1));
    }

    @ParameterizedTest
    @MethodSource("notExactSqlTimes")
    void unrepresentableOrNonMillisCredentialIsDeniedBeforeSelect(Instant end) {
        assertThat(facts.find(expiresAt(end), KEY)).isEmpty();
        verifyNoInteractions(db);
    }

    @ParameterizedTest
    @MethodSource("notExactSqlTimes")
    void unrepresentableOrNonMillisClockIsDeniedBeforeSelect(Instant now) {
        var reader = new ServicePhotoBindingFacts(db, Clock.fixed(now, ZoneOffset.UTC));
        // Use the upper supported deadline so that a low or sub-millisecond clock would
        // pass elapsed-time comparison alone.
        assertThat(reader.find(expiresAt(Instant.parse("9999-12-31T23:59:59.499Z")), KEY)).isEmpty();
        verifyNoInteractions(db);
    }

    @Test
    void failedClockReadIsDeniedWithoutRetaggingAnyJdbcErrors() {
        var incompatibleClock = mock(Clock.class);
        when(incompatibleClock.instant()).thenThrow(new DateTimeException("fixture clock cannot supply a UTC time"));
        var reader = new ServicePhotoBindingFacts(db, incompatibleClock);
        assertThat(reader.find(staff(), KEY)).isEmpty();
        verifyNoInteractions(db);
    }

    @Test
    void unsignedIdParametersRetainExactIdentityAndNoAlternateForm() {
        assertThat(facts.find(customer(), new OriginalKey(STORE, "43", "71", "083", "97", KEY.slot())))
                .isEmpty();
        assertThat(facts.find(customer(), new OriginalKey(STORE, "43", "71", "83",
                "18446744073709551616", KEY.slot()))).isEmpty();
        var largest = new OriginalKey(STORE, "43", "71", "83", "18446744073709551615", KEY.slot());
        returned = List.of(goodRow(largest));
        assertThat(facts.find(customer(), largest)).isPresent();
        assertThat(bound[1]).isEqualTo(largest.media());
        assertThat(sql).contains("m.private_media_id=CAST(? AS UNSIGNED)");
    }

    @Test
    void unavailableCurrentAttachmentAndAmbiguousBindingHaveTheSameEmptyResult() {
        returned = List.of();
        assertThat(facts.find(customer(), KEY)).isEmpty();
        returned = List.of(goodRow(KEY), goodRow(KEY));
        assertThat(facts.find(customer(), KEY)).isEmpty();
    }

    @ParameterizedTest
    @CsvSource({"store_id,12", "service_id,44", "order_id,72", "store_pet_id,84",
            "media_id,96", "media_ref,96", "comparison_group,eyes", "media_side,after",
            "attachment_id,0", "origin_user,0", "origin_staff,unknown", "origin_app,no_app",
            "service_version,0", "object_version_fingerprint,no_version", "result_revision,4294967296",
            "service_internal_status,unknown"})
    void incompleteOrInconsistentProjectedFactsDeny(String column, String value) {
        returned.getFirst().put(column, value);
        assertThat(facts.find(staff(), KEY)).isEmpty();
    }

    @ParameterizedTest
    @CsvSource({"attachment_id,60", "origin_user,32", "origin_staff,42", "service_version,3",
            "origin_app,wx0000000000000003", "result_revision,2", "service_internal_status,in_progress"})
    void recheckDoesNotCarryOldBindingForward(String column, String changed) {
        var earlier = facts.find(staff(), KEY).orElseThrow();
        assertThat(facts.recheck(staff(), earlier)).contains(earlier);
        returned.getFirst().put(column, changed);
        assertThat(facts.recheck(staff(), earlier)).isEmpty();
    }

    @Test
    void recheckRejectsNewStoredVersionEvenWithSameOriginalAndAttachment() {
        var earlier = facts.find(staff(), KEY).orElseThrow();
        returned.getFirst().put("object_version_fingerprint", "c".repeat(64));
        assertThat(facts.recheck(staff(), earlier)).isEmpty();
    }

    @Test
    void customerVisibilityMatchesCurrentServiceNotEarlierResult() {
        for (String status : List.of("not_started", "cancelled", "interrupted")) {
            returned.getFirst().put("service_internal_status", status);
            assertThat(facts.find(customer(), KEY)).isEmpty();
        }
        returned.getFirst().put("service_internal_status", "in_progress");
        assertThat(facts.find(customer(), KEY)).isPresent();
        var after = new OriginalKey(STORE, "43", "71", "83", "97", new Slot(Group.EARS, Side.AFTER));
        returned = List.of(goodRow(after));
        returned.getFirst().put("service_internal_status", "in_progress");
        assertThat(facts.find(customer(), after)).isEmpty();
        returned.getFirst().put("service_internal_status", "completed");
        assertThat(facts.find(customer(), after)).isPresent();
    }

    @Test
    void epochAndDiagnosticOutputDoNotExposeOrFallbackToStoredAuthority() {
        var source = epoch();
        var s = staff();
        var scope = new Scope(s.actor(), s.subject(), source);
        source[0] = 1;
        scope.currentEpoch()[0] = 2;
        var match = facts.find(scope, KEY).orElseThrow();
        assertThat((byte[]) bound[7]).isEqualTo(epoch());
        assertThat(scope.toString()).isEqualTo("PhotoBindingScope[redacted]");
        assertThat(match.toString()).isEqualTo("PhotoBinding[redacted]");
        assertThat(KEY.toString()).isEqualTo("PhotoOriginalKey[redacted]");
        failure = new DataAccessResourceFailureException("fixture-only private detail");
        Fault safe = assertThrows(Fault.class, () -> facts.find(scope, KEY));
        assertThat(safe.status).isEqualTo(503);
        assertThat(safe.code).isEqualTo("DEPENDENCY_UNAVAILABLE");
        assertThat(safe.detail).isNull();
        assertThat(safe.getCause()).isNull();
    }
}
