package com.newpet.auth;

import static com.newpet.core.Data.*;

import com.newpet.core.Data;
import com.newpet.core.Fault;

import org.springframework.stereotype.Component;

import java.time.*;
import java.util.*;

@Component
public class Sessions {
    public record Actor(
            String user,
            String audience,
            String store,
            String staff,
            String role,
            String staffDisplayName,
            String staffVersion,
            boolean selfReported) {
        // For internal permission-checked adapters and pre-V006 fixtures.
        public Actor(String user, String audience, String store, String staff, String role, String display, String version) {
            this(user,audience,store,staff,role,display,version,false);
        }
        public void requireVerifiedPhone() {
            if (selfReported) throw new Fault(403,"VERIFIED_PHONE_REQUIRED");
        }
        public Map<String, Object> context() {
            var staffContext =
                    staff == null
                            ? null
                            : map("store_id", store, "staff_id", staff, "role_key", role);
            if (staffContext != null && "staff".equals(audience)) {
                staffContext.put("staff_display_name", staffDisplayName);
                staffContext.put("row_version", staffVersion);
            }
            var result = map(
                    "platform_user_id",
                    user,
                    "entry_mode",
                    staff == null ? "customer" : "staff",
                    "staff_context",
                    staffContext);
            // Existing verified-account response is unchanged. Never expose a claimed number.
            if (selfReported) result.put("phone_status", "self_reported");
            return result;
        }
    }

    private final Data db;
    private final Secrets secrets;
    private final RestrictedSessions restricted;

    Sessions(Data db, Secrets secrets, RestrictedSessions restricted) {
        this.db = db;
        this.secrets = secrets;
        this.restricted = restricted;
    }

    static String bearer(String header) {
        if (header == null || !header.matches("Bearer [A-Za-z0-9_-]{43}"))
            throw new Fault(401, "AUTH_REQUIRED");
        return header.substring(7);
    }

    public enum Lock {
        NONE,
        NO_RENEWAL,
        USER,
        SESSION,
        STORE,
        STAFF
    }

    private Map<String, Object> membership(String user, Lock lock) {
        String clause =
                switch (lock) {
                    case STORE -> " FOR UPDATE OF t FOR SHARE OF m,s";
                    case STAFF -> " FOR UPDATE OF s FOR SHARE OF m,t";
                    default -> " FOR SHARE";
                };
        return db
                .rows(
                        """
SELECT CAST(m.staff_id AS CHAR) staff,CAST(m.store_id AS CHAR) store,m.staff_role role,
       s.staff_session_generation staff_gen,t.store_staff_session_generation store_gen,
       s.staff_display_name,CAST(s.row_version AS CHAR) row_version
FROM active_staff_membership m JOIN staff s ON s.staff_id=m.staff_id
JOIN store t ON t.store_id=m.store_id WHERE m.platform_user_id=?
    AND s.platform_user_id=m.platform_user_id AND s.store_id=m.store_id AND s.staff_role=m.staff_role
    AND s.staff_status='active' AND t.store_status='active'
"""
                                + clause,
                        user)
                .stream()
                .findFirst()
                .orElse(Map.of());
    }

    Map<String, Object> issue(String app, String audience, String user) {
        return issue(app, audience, user, db.now(), null);
    }

    private Map<String,Object> issue(String app, String audience, String user, Instant issued, Instant priorIdle) {
        var account =
                db
                        .rows(
                                "SELECT auth_version,(verified_mobile IS NOT NULL) has_verified_mobile FROM platform_user WHERE platform_user_id=?"
                                        + " AND account_status='active' FOR SHARE",
                                user)
                        .stream()
                        .findFirst()
                        .orElseThrow(() -> new Fault(403, "ACTION_FORBIDDEN"));
        boolean manual = !hasVerifiedMobile(account);
        if (manual && !"customer".equals(audience)) throw new Fault(403,"VERIFIED_PHONE_REQUIRED");
        var member = manual ? Map.<String,Object>of() : membership(user, Lock.NONE);
        var actor = actor(user, audience, member, manual);
        boolean staff = "staff".equals(audience) && actor.staff() != null;
        String token = secrets.token();
        if ("staff".equals(audience) && !staff) throw new Fault(403, "ACTION_FORBIDDEN");
        Instant end = issued.plus(Duration.ofHours(12));
        Instant idle = priorIdle == null ? issued.plus(Duration.ofHours(2)) : priorIdle;
        if (!db.now().isBefore(idle) || !db.now().isBefore(end)) throw new Fault(401, "SESSION_REVOKED");
        db.write(
                """
INSERT INTO auth_miniapp_session(token_digest,appid,app_audience,platform_user_id,auth_version,
  session_epoch,store_id,staff_id,staff_session_generation,store_staff_session_generation,
  issued_at,idle_expires_at,hard_expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
""",
                Secrets.digest(token),
                app,
                audience,
                user,
                account.get("auth_version"),
                secrets.epoch,
                staff ? actor.store() : null,
                staff ? actor.staff() : null,
                staff ? member.get("staff_gen") : null,
                staff ? member.get("store_gen") : null,
                utc(issued),
                utc(idle),
                utc(end));
        return map(
                "state",
                "authenticated",
                "access_token",
                token,
                "token_type",
                "Bearer",
                "expires_at",
                end.toString(),
                "context",
                actor.context());
    }

    static boolean hasVerifiedMobile(Map<String,Object> row) {
        Object v=row.get("has_verified_mobile");
        return Boolean.TRUE.equals(v) || v instanceof Number n && n.intValue()==1;
    }

    private Actor actor(String user, String audience, Map<String, Object> member, boolean manual) {
        return new Actor(
                user,
                audience,
                (String) member.get("store"),
                (String) member.get("staff"),
                (String) member.get("role"),
                (String) member.get("staff_display_name"),
                (String) member.get("row_version"),manual);
    }

    public Actor require(String header, String audienceHint, String required) {
        return require(header, audienceHint, required, Lock.NONE);
    }

    public Actor require(String header, String audienceHint, String required, Lock lock) {
        secrets.ready();
        byte[] digest = Secrets.digest(bearer(header));
        // Choose the lock before reading the authoritative session. Readers never upgrade a shared
        // lock.
        // A rejected/closed business request does not renew the session or take its X lock.
        // We still verify the live session and membership with the same shared-lock predicates.
        boolean renewalDue = lock != Lock.NO_RENEWAL && !db.rows("""
SELECT token_digest FROM auth_miniapp_session WHERE token_digest=? AND idle_expires_at<hard_expires_at
  AND idle_expires_at<=UTC_TIMESTAMP(3)+INTERVAL 90 MINUTE
""", digest).isEmpty();
        boolean sessionWrite = renewalDue || lock == Lock.SESSION;
        String clause =
                lock == Lock.USER
                        ? (sessionWrite
                                ? " FOR UPDATE OF t,u FOR SHARE OF app"
                                : " FOR UPDATE OF u FOR SHARE OF t,app")
                        : (sessionWrite ? " FOR UPDATE OF t FOR SHARE OF u,app" : " FOR SHARE");
        var current =
                db.rows(
                        """
SELECT CAST(t.platform_user_id AS CHAR) uid,(u.verified_mobile IS NOT NULL) has_verified_mobile,t.app_audience,CAST(t.staff_id AS CHAR) staff,
       CAST(t.store_id AS CHAR) store,t.staff_session_generation staff_gen,t.store_staff_session_generation store_gen
FROM auth_miniapp_session t JOIN platform_user u ON u.platform_user_id=t.platform_user_id
JOIN auth_wechat_app app ON app.appid=t.appid AND app.enabled
JOIN auth_miniapp_issuer issuer ON issuer.appid=app.appid
WHERE t.token_digest=? AND t.session_epoch=? AND t.revoked_at IS NULL AND u.account_status='active'
  AND t.auth_version=u.auth_version AND UTC_TIMESTAMP(3)<LEAST(t.idle_expires_at,t.hard_expires_at)
"""
                                + clause,
                        digest,
                        secrets.epoch);
        if (current.isEmpty()) {
            if(restricted.find(bearer(header),false,false)!=null) {
                RestrictedSessions.customerHint(audienceHint);
                throw new Fault(403,"PHONE_BINDING_REQUIRED");
            }
            throw new Fault(401,"SESSION_REVOKED");
        }
        var row = current.getFirst();
        String aud = row.get("app_audience").toString(), user = row.get("uid").toString();
        if ((audienceHint != null && !audienceHint.equals(aud))
                || (required != null && !required.equals(aud)))
            throw new Fault(403, "APP_AUDIENCE_MISMATCH");
        boolean manual=!hasVerifiedMobile(row);
        if(manual && !"customer".equals(aud)) throw new Fault(403,"VERIFIED_PHONE_REQUIRED");
        var member = manual ? Map.<String,Object>of() : membership(user, lock);
        if (row.get("staff") != null) {
            for (String column : List.of("store", "staff", "staff_gen", "store_gen"))
                if (!Objects.equals(row.get(column), member.get(column)))
                    throw new Fault(401, "SESSION_REVOKED");
        } else if (aud.equals("staff")) member = Map.of();
        if ("staff".equals(required) && member.isEmpty()) throw new Fault(403, "ACTION_FORBIDDEN");
        if (renewalDue) {
            db.write(
                    """
UPDATE auth_miniapp_session SET idle_expires_at=LEAST(hard_expires_at,UTC_TIMESTAMP(3)+INTERVAL 2 HOUR)
WHERE token_digest=? AND idle_expires_at<hard_expires_at AND idle_expires_at<=UTC_TIMESTAMP(3)+INTERVAL 90 MINUTE
""",
                    digest);
        }
        return actor(user, aud, member, manual);
    }

    // Caller transaction holds the original session X lock through issuance and revocation.
    @org.springframework.transaction.annotation.Transactional
    public Map<String,Object> switchContext(String header,String hint,String target) {
        if (!Set.of("customer","staff").contains(target)) throw Fault.bad();
        var actor = require(header,hint,null,Lock.SESSION);
        if (target.equals(actor.audience())) throw new Fault(409,"STATE_CONFLICT");
        var origin = db.one("SELECT appid,issued_at,idle_expires_at FROM auth_miniapp_session WHERE token_digest=?",
                Secrets.digest(bearer(header)));
        var result = issue((String) origin.get("appid"),target,actor.user(),
                Instant.parse(origin.get("issued_at").toString()),Instant.parse(origin.get("idle_expires_at").toString()));
        logout(header);
        return result;
    }

    public Map<String, Object> currentContext(String header,String hint) {
        var context=restricted.current(bearer(header),hint);
        return context!=null?context:require(header,hint,null).context();
    }

    public void revokeCurrent(String header,String hint) {
        if(restricted.logout(bearer(header),hint))return;
        require(header,hint,null,Lock.SESSION);
        logout(header);
    }

    public void logout(String header) {
        db.write(
                "UPDATE auth_miniapp_session SET revoked_at=UTC_TIMESTAMP(3) WHERE token_digest=?"
                    + " AND revoked_at IS NULL",
                Secrets.digest(bearer(header)));
    }
}
