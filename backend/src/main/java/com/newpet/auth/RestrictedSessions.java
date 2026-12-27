package com.newpet.auth;

import static com.newpet.core.Data.*;

import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Component;

/** An AppID-local, phone-unverified principal. Deliberately cannot produce Sessions.Actor. */
@Component
class RestrictedSessions {
    private final Data db;
    private final Secrets secrets;

    RestrictedSessions(Data db, Secrets secrets) {
        this.db = db;
        this.secrets = secrets;
    }

    static Map<String, Object> context() {
        return map("state", "wechat_authenticated", "phone_bound", false);
    }

    private byte[] tag(String domain, String value) {
        return Base64.getUrlDecoder().decode(secrets.tag(domain, value));
    }

    private String aad(byte[] token, String app, Instant end) {
        return Secrets.b64(token) + "|" + app + "|" + Secrets.b64(secrets.epoch) + "|" + end;
    }

    Map<String, Object> issue(String app, WeChat.Identity proof) {
        Instant start = db.now(), end = start.plus(Duration.ofHours(12));
        String token = secrets.token();
        byte[] digest = Secrets.digest(token);
        byte[] sealed = secrets.crypt("wechat-session-key", true,
                db.encode(Authentication.challengeProof(proof)).getBytes(StandardCharsets.UTF_8), aad(digest, app, end));
        db.write("""
INSERT INTO auth_wechat_session(token_digest,appid,session_epoch,identity_digest,sealed_context,
  issued_at,idle_expires_at,hard_expires_at) VALUES(?,?,?,?,?,?,?,?)
""", digest, app, secrets.epoch, tag("wechat-session-identity:" + app, proof.openid()), sealed,
                utc(start), utc(start.plus(Duration.ofHours(2))), utc(end));
        return map("state", "wechat_authenticated", "access_token", token, "token_type", "Bearer",
                "expires_at", end.toString(), "context", context());
    }

    /** Return null only if no live restricted credential matches; never fall back to a user identity. */
    Map<String,Object> find(String token, boolean rebind, boolean lock) {
        secrets.ready();
        return db.rows("""
SELECT s.token_digest,s.appid,s.identity_digest,s.sealed_context,s.idle_expires_at,s.hard_expires_at,
  s.phone_attempt_digest,s.rebind_expires_at,s.target_platform_user_id,s.expected_auth_version
FROM auth_wechat_session s JOIN auth_wechat_app app ON app.appid=s.appid AND app.enabled
JOIN auth_miniapp_issuer issuer ON issuer.appid=app.appid
WHERE s.session_epoch=? AND s.revoked_at IS NULL AND UTC_TIMESTAMP(3)<LEAST(s.idle_expires_at,s.hard_expires_at)
  AND
""" + (rebind ? "s.rebind_token_digest=? AND UTC_TIMESTAMP(3)<s.rebind_expires_at" : "s.token_digest=?")
                + (lock ? " FOR UPDATE OF s FOR SHARE OF app,issuer" : ""), secrets.epoch, Secrets.digest(token))
                .stream().findFirst().orElse(null);
    }

    static void customerHint(String hint) {
        if (hint!=null && !"customer".equals(hint)) throw new Fault(403,"APP_AUDIENCE_MISMATCH");
    }

    // All callers that mutate a restricted row first acquire the issuer lock, then re-read the credential.
    Map<String,Object> live(String token, String hint) {
        var observed = find(token,false,false);
        if (observed==null) return null;
        customerHint(hint);
        var issuer = db.rows("""
SELECT app.appid FROM auth_wechat_app app JOIN auth_miniapp_issuer issuer ON issuer.appid=app.appid
WHERE app.appid=? AND app.enabled FOR SHARE
""", observed.get("appid"));
        if(issuer.isEmpty())throw new Fault(401,"SESSION_REVOKED");
        var row = find(token,false,true);
        if(row==null)throw new Fault(401,"SESSION_REVOKED");
        return row;
    }

    Map<String,Object> current(String token,String hint) {
        var row = live(token,hint);
        if(row==null)return null;
        renew(row);
        return context();
    }

    void renew(Map<String,Object> row) {
        db.write("""
UPDATE auth_wechat_session SET idle_expires_at=LEAST(hard_expires_at,UTC_TIMESTAMP(3)+INTERVAL 2 HOUR)
WHERE token_digest=? AND idle_expires_at<hard_expires_at AND idle_expires_at<=UTC_TIMESTAMP(3)+INTERVAL 90 MINUTE
""",row.get("token_digest"));
    }

    WeChat.Identity proof(Map<String,Object> row) {
        var plain=secrets.crypt("wechat-session-key",false,(byte[])row.get("sealed_context"),
                aad((byte[])row.get("token_digest"),(String)row.get("appid"),Instant.parse(row.get("hard_expires_at").toString())));
        return Authentication.proofInChallenge(db.decode(new String(plain,StandardCharsets.UTF_8)));
    }

    private static final String CLEAR_REBIND = "rebind_token_digest=NULL,rebind_expires_at=NULL,target_platform_user_id=NULL,expected_auth_version=NULL,phone_proof_digest=NULL";
    private static final String REVOKE = "revoked_at=UTC_TIMESTAMP(3),identity_digest=NULL,sealed_context=NULL,phone_attempt_digest=NULL," + CLEAR_REBIND;

    void startPhone(Map<String,Object> row, byte[] attempt) {
        db.write("UPDATE auth_wechat_session SET phone_attempt_digest=?,"+CLEAR_REBIND+" WHERE token_digest=?",
                attempt,row.get("token_digest"));
    }

    void checkAttempt(Map<String,Object> row,byte[] attempt) {
        if(!Arrays.equals(attempt,(byte[])row.get("phone_attempt_digest")))throw Fault.invalidProof();
    }

    Map<String,Object> rebindChallenge(Map<String,Object> row, String user, Object authVersion, String phoneCode) {
        String token=secrets.token();
        Instant end=db.now().plusSeconds(180);
        Instant hard=Instant.parse(row.get("hard_expires_at").toString());
        if(end.isAfter(hard))end=hard;
        db.write("""
UPDATE auth_wechat_session SET phone_attempt_digest=NULL,rebind_token_digest=?,rebind_expires_at=?,
  target_platform_user_id=?,expected_auth_version=?,phone_proof_digest=? WHERE token_digest=?
""",Secrets.digest(token),utc(end),user,authVersion,tag("phone-proof",phoneCode),row.get("token_digest"));
        return map("state","rebind_required","challenge_token",token,"expires_at",end.toString());
    }

    void revokeIdentity(Map<String,Object> row) {
        db.write("UPDATE auth_wechat_session SET "+REVOKE+" WHERE appid=? AND identity_digest=? AND revoked_at IS NULL",
                row.get("appid"),row.get("identity_digest"));
    }

    boolean logout(String token,String hint) {
        var row=live(token,hint);
        if(row==null)return false;
        db.write("UPDATE auth_wechat_session SET "+REVOKE+" WHERE token_digest=?",row.get("token_digest"));
        return true;
    }

    void cancelRebind(String token,String hint,String challenge) {
        var row=live(token,hint);
        if(row==null)throw new Fault(401,"SESSION_REVOKED");
        // Only the caller's precise pending confirmation may be erased. Never
        // reveal another credential's existence or cancel a newer confirmation.
        db.write("UPDATE auth_wechat_session SET "+CLEAR_REBIND+" WHERE token_digest=? AND rebind_token_digest=?",
                row.get("token_digest"),Secrets.digest(challenge));
    }

    void cleanup() {
        // Expiry of a confirmation is enforced on every lookup. The background role
        // must never be able to populate an authorization credential or proof field.
        db.write("DELETE FROM auth_wechat_session WHERE idle_expires_at<=UTC_TIMESTAMP(3) ORDER BY idle_expires_at LIMIT 500");
    }
}
