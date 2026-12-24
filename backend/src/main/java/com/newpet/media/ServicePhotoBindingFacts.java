package com.newpet.media;

import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.media.ServicePhotoCapability.Origin;
import com.newpet.media.ServicePhotoCapability.ServiceState;
import com.newpet.media.ServicePhotoCapability.Side;
import com.newpet.media.ServicePhotoCapability.Slot;
import com.newpet.media.ServicePhotoCapability.Subject;
import java.time.Clock;
import java.time.DateTimeException;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.regex.Pattern;
import org.springframework.dao.DataAccessException;

/** Offline read model only. Not a bean, gateway, or ServicePhotoCapability implementation. */
final class ServicePhotoBindingFacts {
    private static final Pattern APP_ID = Pattern.compile("wx[0-9a-fA-F]{16}");
    private static final Pattern DIGEST = Pattern.compile("[0-9a-f]{64}");
    private static final Pattern REVISION = Pattern.compile("0|[1-9][0-9]{0,9}");
    private static final Set<String> STAFF_ROLES = Set.of("merchant_owner", "store_staff");
    // MySQL 8.0's documented DATETIME range, limited to whole milliseconds.
    private static final Instant MIN_SQL_TIME = Instant.parse("1000-01-01T00:00:00Z");
    private static final Instant MAX_SQL_TIME = Instant.parse("9999-12-31T23:59:59.499Z");

    /**
     * Already authenticated by the same trusted session authority; this class does not mint a
     * Scope. The current control-plane epoch must be supplied independently of the stored row.
     * No request/JSON, bearer, or application configuration adapter is provided.
     */
    record Scope(Actor actor, Subject subject, byte[] currentEpoch) {
        Scope { currentEpoch = copy(currentEpoch); }
        @Override public byte[] currentEpoch() { return copy(currentEpoch); }
        @Override public String toString() { return "PhotoBindingScope[redacted]"; }

        private static byte[] copy(byte[] epoch) { return epoch == null ? null : epoch.clone(); }
    }

    /** Exact store-local original (the pet ID is not the miniapp owner-pet ID). */
    record OriginalKey(String store, String service, String order, String storePet, String media, Slot slot) {
        @Override public String toString() { return "PhotoOriginalKey[redacted]"; }
    }

    /**
     * A database binding fact, not evidence of the stored object or permission to read bytes.
     * versionFingerprint is SHA-256 of the stored version identifier, not the image digest.
     */
    record Binding(OriginalKey key, String attachment, Origin origin, String serviceVersion,
                   String versionFingerprint, ServiceState serviceState, long resultRevision) {
        @Override public String toString() { return "PhotoBinding[redacted]"; }
    }

    // One read checks the session and the current resource in the same database snapshot.
    // Not a reusable grant: future callers need a fresh read, not a pre-restore or long-lived snapshot.
    // Unsigned casts preserve precision for existing unsigned BIGINT identifiers.
    // Binary comparisons use the exact original reference/slot, not the VARCHAR collation.
    private static final String SELECT = """
SELECT CAST(t.store_id AS CHAR) store_id,CAST(r.service_record_id AS CHAR) service_id,
       CAST(o.order_id AS CHAR) order_id,CAST(p.store_pet_id AS CHAR) store_pet_id,
       CAST(m.private_media_id AS CHAR) media_id,CAST(a.media_attachment_id AS CHAR) attachment_id,
       sm.comparison_group,sm.media_side,sm.media_ref,r.service_internal_status,
       CAST(r.service_record_version AS CHAR) service_version,CAST(r.result_revision AS CHAR) result_revision,
       CAST(m.uploaded_by_user_id AS CHAR) origin_user,CAST(m.uploaded_by_staff_id AS CHAR) origin_staff,
       m.upload_appid origin_app,LOWER(SHA2(m.object_version,256)) object_version_fingerprint
FROM private_media m
JOIN private_media_attachment a ON a.private_media_id=m.private_media_id
  AND a.scope_kind=m.scope_kind AND a.scope_id=m.scope_id AND a.media_purpose=m.media_purpose
  AND a.detached_at IS NULL AND a.resource_kind='service_record'
JOIN store t ON t.store_id=m.store_id AND t.store_id=m.scope_id AND t.store_status='active'
JOIN service_record r ON r.store_id=t.store_id AND r.service_record_id=a.resource_id
JOIN service_media sm ON sm.store_id=r.store_id AND sm.service_record_id=r.service_record_id
  AND a.resource_slot=CAST(CONCAT(sm.comparison_group,':',sm.media_side) AS BINARY)
  AND CAST(sm.media_ref AS BINARY)=CAST(CAST(m.private_media_id AS CHAR) AS BINARY)
JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
JOIN consumption_order_item li ON li.store_id=o.store_id AND li.order_id=o.order_id
  AND li.order_item_id=r.order_item_id AND li.store_pet_id=r.store_pet_id
  AND li.customer_id=o.customer_id AND li.item_kind='service'
JOIN store_customer c ON c.store_id=o.store_id AND c.customer_id=o.customer_id
JOIN store_pet p ON p.store_id=c.store_id AND p.customer_id=c.customer_id AND p.store_pet_id=r.store_pet_id
JOIN staff uploader ON uploader.store_id=t.store_id AND uploader.staff_id=m.uploaded_by_staff_id
  AND uploader.platform_user_id=m.uploaded_by_user_id
JOIN auth_wechat_app upload_app ON upload_app.appid=m.upload_appid AND (upload_app.app_audience='staff' OR EXISTS (SELECT 1 FROM auth_miniapp_issuer current_upload WHERE current_upload.appid=m.upload_appid))
JOIN auth_miniapp_session s ON s.token_digest=?
JOIN platform_user u ON u.platform_user_id=s.platform_user_id AND u.account_status='active'
  AND u.auth_version=s.auth_version
JOIN auth_wechat_app app ON app.appid=s.appid AND app.enabled
JOIN auth_miniapp_issuer active_app ON active_app.appid=app.appid
WHERE m.private_media_id=CAST(? AS UNSIGNED) AND t.store_id=CAST(? AS UNSIGNED)
  AND r.service_record_id=CAST(? AS UNSIGNED) AND o.order_id=CAST(? AS UNSIGNED)
  AND p.store_pet_id=CAST(? AS UNSIGNED) AND a.resource_slot=CAST(? AS BINARY)
  AND s.session_epoch=? AND s.appid=? AND s.app_audience=? AND s.platform_user_id=CAST(? AS UNSIGNED)
  AND s.revoked_at IS NULL AND s.issued_at<=UTC_TIMESTAMP(3)
  AND LEAST(s.idle_expires_at,s.hard_expires_at)=?
  AND UTC_TIMESTAMP(3)<LEAST(s.idle_expires_at,s.hard_expires_at)
  AND m.scope_kind='store' AND m.media_purpose='service_photo'
  AND m.media_state='verified' AND m.revoked_at IS NULL
  AND OCTET_LENGTH(m.object_version)>0 AND m.verified_sha256 IS NOT NULL
  AND m.upload_expires_at=DATE_ADD(m.issued_at, INTERVAL 10 MINUTE)
  AND m.issued_at<=m.verified_at AND m.verified_at<m.upload_expires_at
  AND m.verified_at<=a.attached_at AND a.attached_at<=UTC_TIMESTAMP(3)
  AND ((m.declared_mime='image/jpeg' AND m.declared_size BETWEEN 3 AND 10485760)
       OR (m.declared_mime='image/png' AND m.declared_size BETWEEN 8 AND 10485760))
""";
    private static final String STAFF = """
  AND s.store_id=t.store_id AND s.staff_id=CAST(? AS UNSIGNED)
  AND t.store_staff_session_generation=s.store_staff_session_generation
  AND EXISTS (
    SELECT 1 FROM active_staff_membership membership
    JOIN staff current_staff ON current_staff.store_id=membership.store_id AND current_staff.staff_id=membership.staff_id
      AND current_staff.platform_user_id=membership.platform_user_id AND current_staff.staff_role=membership.staff_role
    WHERE membership.store_id=t.store_id AND membership.staff_id=s.staff_id AND membership.platform_user_id=s.platform_user_id
      AND membership.staff_role=? AND current_staff.staff_status='active'
      AND current_staff.staff_session_generation=s.staff_session_generation)
""";
    private static final String CUSTOMER = """
  AND s.store_id IS NULL AND s.staff_id IS NULL
  AND c.binding_state='bound' AND c.platform_user_id=s.platform_user_id
  AND p.owner_pet_id IS NOT NULL AND p.owner_platform_user_id=s.platform_user_id
  AND (r.service_internal_status='completed'
       OR (r.service_internal_status='in_progress' AND (r.result_revision=0 OR sm.media_side='before')))
""";

    private final Data db;
    private final Clock clock;

    ServicePhotoBindingFacts(Data db, Clock clock) {
        this.db = Objects.requireNonNull(db);
        this.clock = Objects.requireNonNull(clock);
    }

    Optional<Binding> find(Scope scope, OriginalKey key) {
        if (!validKey(key) || !validScope(scope, key.store())) return Optional.empty();
        var who = scope.subject();
        var args = new ArrayList<Object>(List.of(
                HexFormat.of().parseHex(who.session().tokenDigestHex()), key.media(), key.store(), key.service(),
                key.order(), key.storePet(), code(key.slot().group()) + ":" + code(key.slot().side()),
                scope.currentEpoch(), who.appId(), who.audience(), who.user(), Data.utc(who.validUntil())));
        boolean staff = "staff".equals(who.audience());
        if (staff) {
            args.add(who.staff());
            args.add(scope.actor().role());
        }
        List<Map<String, Object>> rows;
        try {
            rows = db.rows(SELECT + (staff ? STAFF : CUSTOMER) + "LIMIT 2", args.toArray());
        } catch (DataAccessException error) {
            // No SQL driver message or binding parameters reach the caller.
            throw Fault.unavailable();
        }
        if (rows == null || rows.size() != 1 || rows.getFirst() == null) return Optional.empty();
        return map(rows.getFirst(), key, staff);
    }

    /** Compare an earlier binding to the current original; never follow a replacement. */
    Optional<Binding> recheck(Scope scope, Binding expected) {
        return expected == null ? Optional.empty() : find(scope, expected.key()).filter(expected::equals);
    }

    private boolean validScope(Scope scope, String store) {
        if (scope == null || scope.currentEpoch == null || scope.currentEpoch.length != 16
                || scope.actor() == null || scope.subject() == null) return false;
        Actor actor = scope.actor();
        Subject who = scope.subject();
        if (who.session() == null || !matches(DIGEST, who.session().tokenDigestHex())
                || !matches(APP_ID, who.appId()) || !id(who.user()) || !who.user().equals(actor.user())
                || !Objects.equals(who.audience(), actor.audience())
                || !beforeDeadline(who.validUntil())) return false;
        if ("staff".equals(who.audience())) {
            return store.equals(who.store()) && who.store().equals(actor.store())
                    && id(who.staff()) && who.staff().equals(actor.staff())
                    && actor.role() != null && STAFF_ROLES.contains(actor.role());
        }
        // A customer may also have staff membership, but never uses it in this audience.
        return "customer".equals(who.audience()) && who.store() == null && who.staff() == null;
    }

    private boolean beforeDeadline(Instant deadline) {
        if (!exactSqlTime(deadline)) return false;
        Instant now;
        try {
            now = clock.instant();
        } catch (DateTimeException invalidClock) {
            return false;
        }
        // Do not round either side: a changed value is not the verified session deadline.
        return exactSqlTime(now) && now.isBefore(deadline);
    }

    private static boolean exactSqlTime(Instant value) {
        return value != null && !value.isBefore(MIN_SQL_TIME) && !value.isAfter(MAX_SQL_TIME)
                && value.getNano() % 1_000_000 == 0;
    }

    private static boolean validKey(OriginalKey key) {
        return key != null && id(key.store()) && id(key.service()) && id(key.order())
                && id(key.storePet()) && id(key.media()) && key.slot() != null
                && key.slot().group() != null && key.slot().side() != null;
    }

    private static Optional<Binding> map(Map<String, Object> row, OriginalKey key, boolean staff) {
        String attachment = text(row, "attachment_id"), originUser = text(row, "origin_user");
        String originStaff = text(row, "origin_staff"), originApp = text(row, "origin_app");
        String version = text(row, "service_version"), fingerprint = text(row, "object_version_fingerprint");
        String revision = text(row, "result_revision");
        if (!key.store().equals(text(row, "store_id")) || !key.service().equals(text(row, "service_id"))
                || !key.order().equals(text(row, "order_id")) || !key.storePet().equals(text(row, "store_pet_id"))
                || !key.media().equals(text(row, "media_id")) || !key.media().equals(text(row, "media_ref"))
                || !code(key.slot().group()).equals(text(row, "comparison_group"))
                || !code(key.slot().side()).equals(text(row, "media_side"))
                || !id(attachment) || !id(originUser) || !id(originStaff) || !matches(APP_ID, originApp)
                || !id(version) || !matches(DIGEST, fingerprint) || !matches(REVISION, revision)) {
            return Optional.empty();
        }
        var state = state(text(row, "service_internal_status"));
        long result = Long.parseLong(revision);
        if (state == null || result > 4_294_967_295L || !staff
                && !(state == ServiceState.COMPLETED || state == ServiceState.IN_PROGRESS
                    && (result == 0 || key.slot().side() == Side.BEFORE))) return Optional.empty();
        return Optional.of(new Binding(key, attachment, new Origin(key.store(), originUser, originStaff, originApp),
                version, fingerprint, state, result));
    }

    private static ServiceState state(String value) {
        if (value == null) return null;
        return switch (value) {
            case "not_started" -> ServiceState.NOT_STARTED;
            case "in_progress" -> ServiceState.IN_PROGRESS;
            case "completed" -> ServiceState.COMPLETED;
            case "cancelled" -> ServiceState.CANCELLED;
            case "interrupted" -> ServiceState.INTERRUPTED;
            default -> null;
        };
    }

    private static String code(Enum<?> value) { return value.name().toLowerCase(Locale.ROOT); }

    private static String text(Map<String, Object> row, String key) {
        return row.get(key) instanceof String value ? value : null;
    }

    private static boolean id(String value) {
        try { Data.id(value); return true; }
        catch (Fault bad) { return false; }
    }

    private static boolean matches(Pattern pattern, String value) {
        return value != null && pattern.matcher(value).matches();
    }
}
