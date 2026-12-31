package com.newpet.platform;

import static com.newpet.core.Data.map;

import com.newpet.auth.Secrets;
import com.newpet.auth.Traffic;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.sql.init.dependency.DependsOnDatabaseInitialization;
import org.springframework.core.env.Environment;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Isolated web session authority; no miniapp identity or token participates. */
@Service
@DependsOnDatabaseInitialization
@ConditionalOnProperty(name = "newpet.platform.web.enabled", havingValue = "true")
public class PlatformAdminAuth {
    private static final Duration IDLE = Duration.ofMinutes(30);
    private static final Duration HARD = Duration.ofHours(8);
    private final Data db;
    private final Traffic traffic;
    private final PlatformPasswordHash hashes = new PlatformPasswordHash();
    private final SecureRandom random = new SecureRandom();
    private final String dummyHash;
    private final byte[] recoveryEpochDigest;

    PlatformAdminAuth(Data db, Traffic traffic, Environment environment) {
        this.db = db;
        this.traffic = traffic;
        recoveryEpochDigest = recoveryEpoch(environment.getProperty("NEWPET_PLATFORM_SESSION_EPOCH"));
        // Explicitly enabled platform service must not advertise readiness against an old/missing schema.
        db.rows("""
            SELECT platform_admin_id,login_name,display_name,password_hash,account_status,auth_version,
                   created_at,password_changed_at FROM platform_admin LIMIT 0
            """);
        db.rows("""
            SELECT token_digest,platform_admin_id,auth_version,recovery_epoch_digest,session_created_at,
                   idle_expires_at,hard_expires_at,revoked_at FROM platform_admin_session LIMIT 0
            """);
        dummyHash = hashes.hash(token().toCharArray());
    }

    /** Separate deployment-controlled epoch. No default, not stored in DB/DB backup; hash only in sessions. */
    static byte[] recoveryEpoch(String configured) {
        if (configured == null || !configured.matches("[A-Za-z0-9+/]{43}="))
            throw new IllegalStateException("Platform session recovery epoch must be a configured random 32-byte Base64 value");
        byte[] bytes = Base64.getDecoder().decode(configured);
        try {
            if (bytes.length != 32 || !Base64.getEncoder().encodeToString(bytes).equals(configured))
                throw new IllegalStateException("Platform session recovery epoch must be a configured random 32-byte Base64 value");
            // Explicitly reject an all-zero placeholder, without printing the actual configured value.
            boolean nonzero=false;
            for (byte b:bytes) nonzero |= b!=0;
            if (!nonzero) throw new IllegalStateException("Platform session recovery epoch must be randomly generated");
            return Secrets.digest(configured);
        } finally {
            Arrays.fill(bytes,(byte)0);
        }
    }

    public record Login(Map<String,Object> profile, String token) {}
    private record Principal(Map<String,Object> admin, byte[] digest) {}

    public static String loginName(String name) {
        if (name == null || !name.matches("[a-z0-9][a-z0-9_.-]{2,63}")) throw Fault.bad();
        return name;
    }

    private static Fault unauthorized() { return new Fault(401, "PLATFORM_AUTH_REQUIRED"); }
    private static Fault badCredentials() { return new Fault(401, "PLATFORM_INVALID_CREDENTIALS"); }

    @Transactional
    public Login login(String name, String password, String ip, String requestId) {
        traffic.limit("platform-login-ip", ip, 20, 60, true);
        // Malformed identifiers are not a username enumeration channel.
        var valid = name != null && name.matches("[a-z0-9][a-z0-9_.-]{2,63}");
        traffic.limit("platform-login-account", valid ? name : "<invalid>", 8, 60, true);
        Map<String,Object> admin = valid ? db.rows(
                "SELECT * FROM platform_admin WHERE login_name=? FOR UPDATE", name)
                .stream().findFirst().orElse(null) : null;
        boolean matched = verify(password, admin == null ? dummyHash : (String)admin.get("password_hash"));
        if (!matched || admin == null || !"active".equals(admin.get("account_status"))) throw badCredentials();
        audit(admin, "platform.admin.login", requestId);
        return issue(admin, db.now());
    }

    @Transactional
    public Map<String,Object> session(String token) {
        return profile(require(token).admin());
    }

    @Transactional
    public Login changeProfile(String token, String display, String name, String currentPassword, String requestId) {
        Principal principal = require(token);
        Map<String,Object> admin = principal.admin();
        String id = id(admin);
        if (display == null || Data.blankText(display) || display.codePointCount(0, display.length()) > 100)
            throw Fault.bad();
        loginName(name);
        boolean renamed = !name.equals(admin.get("login_name"));
        if (renamed) {
            requirePassword(admin, currentPassword);
            try {
                db.write("UPDATE platform_admin SET login_name=?,display_name=?,auth_version=auth_version+1 WHERE platform_admin_id=?",
                        name, display, id);
            } catch (DuplicateKeyException e) {
                throw new Fault(409, "PLATFORM_LOGIN_NAME_TAKEN");
            }
            revokeAll(id);
            var changed = admin(id);
            auditProfile(admin, changed, "platform.admin.profile.rename", requestId);
            return issue(changed, db.now());
        }
        db.write("UPDATE platform_admin SET display_name=? WHERE platform_admin_id=?", display, id);
        var changed = admin(id);
        auditProfile(admin, changed, "platform.admin.profile.update", requestId);
        return new Login(profile(changed), null);
    }

    @Transactional
    public Login changePassword(String token, String current, String replacement, String requestId) {
        Principal principal = require(token);
        Map<String,Object> admin = principal.admin();
        String id = id(admin);
        requirePassword(admin, current);
        if (replacement == null || replacement.length() < 12 || replacement.length() > 128 || Data.blankText(replacement))
            throw Fault.bad();
        if (verify(replacement, (String)admin.get("password_hash"))) throw new Fault(422, "PLATFORM_PASSWORD_UNCHANGED");
        char[] value = replacement.toCharArray();
        String encoded;
        try { encoded = hashes.hash(value); } finally { Arrays.fill(value, '\0'); }
        db.write("UPDATE platform_admin SET password_hash=?,auth_version=auth_version+1,password_changed_at=? WHERE platform_admin_id=?",
                encoded, Data.utc(db.now()), id);
        revokeAll(id);
        var changed = admin(id);
        auditStates(admin, "platform.admin.password.change", requestId, versionState(admin),
                map("outcome","success","auth_version",changed.get("auth_version").toString()));
        return issue(changed, db.now());
    }

    @Transactional
    public void logout(String token, String requestId) {
        Principal principal = require(token);
        db.write("UPDATE platform_admin_session SET revoked_at=? WHERE token_digest=?", Data.utc(db.now()), principal.digest());
        audit(principal.admin(), "platform.admin.logout", requestId);
    }

    private void requirePassword(Map<String,Object> admin, String current) {
        traffic.limit("platform-profile-password", id(admin), 8, 60, true);
        if (!verify(current, (String)admin.get("password_hash"))) throw badCredentials();
    }

    private static String id(Map<String,Object> admin) { return admin.get("platform_admin_id").toString(); }
    private Map<String,Object> admin(String id) {
        return db.one("SELECT * FROM platform_admin WHERE platform_admin_id=?", id);
    }
    private static Map<String,Object> profile(Map<String,Object> a) {
        return map("platform_admin_id", id(a), "login_name", a.get("login_name"), "display_name", a.get("display_name"));
    }
    private Principal require(String token) {
        if (token == null || !token.matches("[A-Za-z0-9_-]{43}")) throw unauthorized();
        byte[] digest = Secrets.digest(token);
        // Global lock order: admin first, then session. Recheck token after acquiring the admin lock.
        var pointer = db.rows("SELECT platform_admin_id FROM platform_admin_session WHERE token_digest=?", digest);
        if (pointer.isEmpty()) throw unauthorized();
        String id = pointer.getFirst().get("platform_admin_id").toString();
        var admins = db.rows("SELECT * FROM platform_admin WHERE platform_admin_id=? FOR UPDATE", id);
        if (admins.isEmpty() || !"active".equals(admins.getFirst().get("account_status"))) throw unauthorized();
        var a = admins.getFirst();
        Instant now = db.now();
        var eligible = db.rows("""
                SELECT hard_expires_at FROM platform_admin_session
                WHERE token_digest=? AND platform_admin_id=? AND auth_version=? AND recovery_epoch_digest=? AND revoked_at IS NULL
                  AND idle_expires_at>? AND hard_expires_at>? FOR UPDATE
                """, digest, id, a.get("auth_version"), recoveryEpochDigest, Data.utc(now), Data.utc(now));
        if (eligible.isEmpty()) throw unauthorized();
        db.write("UPDATE platform_admin_session SET idle_expires_at=LEAST(hard_expires_at,?) WHERE token_digest=?",
                Data.utc(now.plus(IDLE)), digest);
        return new Principal(a, digest);
    }
    private void revokeAll(String id) {
        db.write("UPDATE platform_admin_session SET revoked_at=? WHERE platform_admin_id=? AND revoked_at IS NULL",
                Data.utc(db.now()), id);
    }
    private Login issue(Map<String,Object> a, Instant now) {
        String token = token();
        db.write("""
                INSERT INTO platform_admin_session(token_digest,platform_admin_id,auth_version,recovery_epoch_digest,session_created_at,idle_expires_at,hard_expires_at)
                VALUES(?,?,?,?,?,?,?)
                """, Secrets.digest(token), id(a), a.get("auth_version"), recoveryEpochDigest, Data.utc(now),
                Data.utc(now.plus(IDLE)), Data.utc(now.plus(HARD)));
        return new Login(profile(a), token);
    }
    private String token() {
        byte[] raw = new byte[32];
        random.nextBytes(raw);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(raw);
    }
    private boolean verify(String password, String encoded) {
        if (password == null || password.isEmpty() || password.length() > 128) return false;
        char[] value = password.toCharArray();
        try { return hashes.verify(value, encoded); } finally { Arrays.fill(value, '\0'); }
    }
    private static Map<String,Object> versionState(Map<String,Object> a) {
        return map("auth_version",a.get("auth_version").toString());
    }
    private static Map<String,Object> auditProfileState(Map<String,Object> a) {
        // Explicit allowlist: never serialize the admin DB row, which also contains password_hash.
        return map("login_name",a.get("login_name"),"display_name",a.get("display_name"),
                "auth_version",a.get("auth_version").toString());
    }
    private void auditProfile(Map<String,Object> before, Map<String,Object> after, String action, String requestId) {
        var newState=auditProfileState(after);
        newState.put("outcome","success");
        auditStates(before,action,requestId,auditProfileState(before),newState);
    }
    private void audit(Map<String,Object> a, String action, String requestId) {
        auditStates(a,action,requestId,null,map("outcome","success"));
    }
    private void auditStates(Map<String,Object> a, String action, String requestId,
                             Map<String,Object> oldState, Map<String,Object> newState) {
        db.write("""
                INSERT INTO audit_log(actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,related_request_id,audit_created_at)
                VALUES('platform',?,?,'platform_admin',?,?,?,?,?)
                """, id(a), action, id(a), oldState==null?null:db.encode(oldState), db.encode(newState), requestId, Data.utc(db.now()));
    }
}
