package com.newpet.auth;

import static com.newpet.core.Data.*;

import com.newpet.core.Data;
import com.newpet.core.Fault;

import org.springframework.stereotype.Component;

import java.time.*;
import java.util.*;

@Component
public class Sessions {
    public record Actor(String user, String audience, String store, String staff, String role) {
        public Map<String, Object> context() {
            return map(
                    "platform_user_id",
                    user,
                    "entry_mode",
                    staff == null ? "customer" : "staff",
                    "staff_context",
                    staff == null
                            ? null
                            : map("store_id", store, "staff_id", staff, "role_key", role));
        }
    }

    private final Data db;
    private final Secrets secrets;

    Sessions(Data db, Secrets secrets) {
        this.db = db;
        this.secrets = secrets;
    }

    static String bearer(String header) {
        if (header == null || !header.matches("Bearer [A-Za-z0-9_-]{43}"))
            throw new Fault(401, "AUTH_REQUIRED");
        return header.substring(7);
    }

    public enum Lock {
        NONE,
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
       s.staff_session_generation staff_gen,t.store_staff_session_generation store_gen
FROM active_staff_membership m JOIN staff s ON s.staff_id=m.staff_id
JOIN store t ON t.store_id=m.store_id WHERE m.platform_user_id=?
    AND s.staff_status='active' AND t.store_status='active'
"""
                                + clause,
                        user)
                .stream()
                .findFirst()
                .orElse(Map.of());
    }

    Map<String, Object> issue(String app, String audience, String user) {
        var account =
                db
                        .rows(
                                "SELECT auth_version FROM platform_user WHERE platform_user_id=?"
                                        + " AND account_status='active' FOR SHARE",
                                user)
                        .stream()
                        .findFirst()
                        .orElseThrow(() -> new Fault(403, "ACTION_FORBIDDEN"));
        var member = membership(user, Lock.NONE);
        var actor = actor(user, audience, member);
        boolean staff = "staff".equals(audience) && actor.staff() != null;
        String token = secrets.token();
        Instant now = db.now(), end = now.plus(Duration.ofHours(12));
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
                utc(now),
                utc(now.plus(Duration.ofHours(2))),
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

    private Actor actor(String user, String audience, Map<String, Object> member) {
        return new Actor(
                user,
                audience,
                (String) member.get("store"),
                (String) member.get("staff"),
                (String) member.get("role"));
    }

    public Actor require(String header, String audienceHint, String required) {
        return require(header, audienceHint, required, Lock.NONE);
    }

    public Actor require(String header, String audienceHint, String required, Lock lock) {
        secrets.ready();
        byte[] digest = Secrets.digest(bearer(header));
        // Choose the lock before reading the authoritative session. Readers never upgrade a shared
        // lock.
        var timing =
                db.rows(
                        """
SELECT token_digest FROM auth_miniapp_session WHERE token_digest=? AND idle_expires_at<hard_expires_at
  AND idle_expires_at<=UTC_TIMESTAMP(3)+INTERVAL 90 MINUTE
""",
                        digest);
        boolean renewalDue = !timing.isEmpty();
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
SELECT CAST(t.platform_user_id AS CHAR) uid,t.app_audience,CAST(t.staff_id AS CHAR) staff,
       CAST(t.store_id AS CHAR) store,t.staff_session_generation staff_gen,t.store_staff_session_generation store_gen
FROM auth_miniapp_session t JOIN platform_user u ON u.platform_user_id=t.platform_user_id
JOIN auth_wechat_app app ON app.appid=t.appid AND app.enabled
WHERE t.token_digest=? AND t.session_epoch=? AND t.revoked_at IS NULL AND u.account_status='active'
  AND t.auth_version=u.auth_version AND UTC_TIMESTAMP(3)<LEAST(t.idle_expires_at,t.hard_expires_at)
"""
                                + clause,
                        digest,
                        secrets.epoch);
        if (current.isEmpty()) throw new Fault(401, "SESSION_REVOKED");
        var row = current.getFirst();
        String aud = row.get("app_audience").toString(), user = row.get("uid").toString();
        if ((audienceHint != null && !audienceHint.equals(aud))
                || (required != null && !required.equals(aud)))
            throw new Fault(403, "APP_AUDIENCE_MISMATCH");
        var member = membership(user, lock);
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
        return actor(user, aud, member);
    }

    public Map<String, Object> currentContext(Actor actor) {
        var context = actor.context();
        if (actor.staff() != null && "staff".equals(actor.audience())) {
            var staff =
                    db.one(
                            """
SELECT staff_display_name,CAST(row_version AS CHAR) row_version FROM staff WHERE store_id=? AND staff_id=?
""",
                            actor.store(),
                            actor.staff());
            staff.putAll(
                    map(
                            "store_id",
                            actor.store(),
                            "staff_id",
                            actor.staff(),
                            "role_key",
                            actor.role()));
            context.put("staff_context", staff);
        }
        return context;
    }

    public void logout(String header) {
        db.write(
                "UPDATE auth_miniapp_session SET revoked_at=UTC_TIMESTAMP(3) WHERE token_digest=?"
                    + " AND revoked_at IS NULL",
                Secrets.digest(bearer(header)));
    }
}
