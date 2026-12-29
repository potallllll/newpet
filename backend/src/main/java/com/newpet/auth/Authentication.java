package com.newpet.auth;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.core.Data;
import com.newpet.core.Fault;

import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import java.nio.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

@Service
public class Authentication {
    private final Data db;
    private final Sessions sessions;
    private final RestrictedSessions restricted;
    private final Secrets secrets;
    private final Traffic traffic;
    private final WeChat wx;
    private final TransactionTemplate tx;

    Authentication(
            Data db,
            Sessions sessions,
            RestrictedSessions restricted,
            Secrets secrets,
            Traffic traffic,
            WeChat wx,
            TransactionTemplate tx) {
        this.db = db;
        this.sessions = sessions;
        this.restricted = restricted;
        this.secrets = secrets;
        this.traffic = traffic;
        this.wx = wx;
        this.tx = tx;
    }

    public Map<String, Object> exchange(String audience, String code, String ip) {
        if (!"customer".equals(audience)) throw new Fault(403, "APP_AUDIENCE_MISMATCH");
        String app = wx.app(audience);
        traffic.limit("login-ip", ip, 30, 60, true);
        traffic.limit("login-app", app, 300, 60, true);
        var proof = wx.exchange(audience, app, code);
        return tx.execute(
                status -> {
                    var ns = appNamespace(app, audience);
                    var binding =
                            db.rows(
                                    "SELECT b.platform_user_id,(u.verified_mobile IS NOT NULL) has_verified_mobile FROM wechat_binding b JOIN platform_user u USING(platform_user_id)"
                                            + " WHERE b.appid=? AND b.openid=? FOR UPDATE",
                                    app,
                                    proof.openid());
                    if (!binding.isEmpty()) {
                        String user = binding.getFirst().get("platform_user_id").toString();
                        if (Sessions.hasVerifiedMobile(binding.getFirst())) linkGroup(ns, proof, user, app, false);
                        return sessions.issue(app, audience, user);
                    }
                    return restricted.issue(app, proof);
                });
    }

    // Private, sealed challenge format only; there is no new request/response or SQL field.
    static Map<String, Object> challengeProof(WeChat.Identity proof) {
        return map("openid", proof.openid(), "unionid", proof.unionid(), "identity_evidence_version", 1);
    }

    static WeChat.Identity proofInChallenge(JsonNode ctx) {
        var proof = WeChat.Identity.fromEvidence(ctx);
        var version = ctx.path("identity_evidence_version");
        // Older writers could already have converted the upstream subject to a string.
        // Keep a legitimate app-local identity; a new exchange can supply fresh grouping proof.
        return version.isIntegralNumber() && version.canConvertToInt() && version.intValue() == 1
                ? proof
                : new WeChat.Identity(proof.openid(), null);
    }

    private byte[] appNamespace(String app, String aud) {
        var rows =
                db.rows(
                        "SELECT app.open_platform_namespace ns FROM auth_wechat_app app"
                                + " JOIN auth_miniapp_issuer issuer ON issuer.appid=app.appid"
                                + " WHERE app.appid=? AND app.enabled FOR UPDATE",
                        app);
        if (rows.isEmpty()) throw Fault.unavailable();
        byte[] ns = (byte[]) rows.getFirst().get("ns");
        if (wx.local() && !Arrays.equals(ns, "newpet-k1-local".getBytes(StandardCharsets.UTF_8)))
            throw Fault.unavailable();
        return ns;
    }

    private byte[] unionDigest(byte[] ns, String union) {
        try {
            var hash = MessageDigest.getInstance("SHA-256");
            for (byte[] part :
                    List.of(
                            "newpet:wechat:unionid:v1".getBytes(StandardCharsets.UTF_8),
                            ns,
                            union.getBytes(StandardCharsets.UTF_8))) {
                hash.update(ByteBuffer.allocate(4).putInt(part.length).array());
                hash.update(part);
            }
            return hash.digest();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private void linkGroup(
            byte[] ns, WeChat.Identity proof, String user, String app, boolean strict) {
        if (proof.unionid() == null) return;
        byte[] digest = unionDigest(ns, proof.unionid());
        db.write(
                """
INSERT INTO auth_wechat_group(open_platform_namespace,unionid_digest,platform_user_id,group_state,evidence_observed_at)
VALUES(?,?,?,'active',UTC_TIMESTAMP(3)) ON DUPLICATE KEY UPDATE wechat_group_id=wechat_group_id
""",
                ns,
                digest,
                user);
        var group =
                db.rows(
                        """
SELECT wechat_group_id FROM auth_wechat_group WHERE open_platform_namespace=? AND unionid_digest=?
AND platform_user_id=? AND group_state='active' FOR UPDATE
""",
                        ns,
                        digest,
                        user);
        if (group.isEmpty()) {
            if (strict) throw new Fault(409, "ACCOUNT_BINDING_CONFLICT");
            return;
        }
        db.write(
                """
INSERT INTO auth_wechat_binding_group(appid,openid,platform_user_id,open_platform_namespace,wechat_group_id,linked_at)
VALUES (?,?,?,?,?,UTC_TIMESTAMP(3)) ON DUPLICATE KEY UPDATE openid=openid
""",
                app,
                proof.openid(),
                user,
                ns,
                group.getFirst().get("wechat_group_id"));
    }

    public Map<String, Object> phone(
            String authorization, String code, String ip, String hint, String requestId) {
        String token = Sessions.bearer(authorization);
        traffic.limit("phone-ip", ip, 15, 60, true);
        traffic.limit("challenge", token, 5, 300, true);
        var observed = restricted.find(token, false, false);
        if (observed == null) throw new Fault(401, "SESSION_REVOKED");
        RestrictedSessions.customerHint(hint);
        String app = observed.get("appid").toString(), aud = "customer";
        if (!wx.app(aud).equals(app)) throw Fault.invalidProof();
        // Reserve a unique latest attempt and clear any prior confirmation BEFORE provider I/O.
        // A delayed/duplicated response cannot promote a logged-out or superseded credential.
        byte[] attempt = secrets.random(32);
        tx.executeWithoutResult(status -> {
            appNamespace(app, aud);
            var row = restricted.find(token,false,true);
            if(row==null)throw new Fault(401,"SESSION_REVOKED");
            restricted.startPhone(row,attempt);
        });
        String mobile = wx.phone(aud, app, code);
        traffic.limit("verified-mobile", mobile, 5, 900, true);
        return tx.execute(
                status -> {
                    byte[] ns = appNamespace(app, aud);
                    var row = restricted.find(token,false,true);
                    if(row==null)throw new Fault(401,"SESSION_REVOKED");
                    restricted.checkAttempt(row,attempt);
                    var proof = restricted.proof(row);
                    var linked =
                            db.rows(
                                    """
SELECT u.verified_mobile FROM wechat_binding b JOIN platform_user u ON u.platform_user_id=b.platform_user_id
WHERE b.appid=? AND b.openid=? FOR SHARE
""",
                                    app,
                                    proof.openid());
                    if (!linked.isEmpty()
                            && !mobile.equals(linked.getFirst().get("verified_mobile")))
                        throw new Fault(409, "ACCOUNT_BINDING_CONFLICT");
                    // A number reported by another identity is reserved but is NOT ownership evidence.
                    // Never offer a rebind, even if the caller now possesses a provider proof.
                    if (!db.rows("SELECT 1 FROM platform_user WHERE mobile_claim_key=? AND verified_mobile IS NULL FOR UPDATE",mobile).isEmpty())
                        throw new Fault(409,"ACCOUNT_BINDING_CONFLICT");
                    var priorAccount = db.rows("SELECT platform_user_id FROM platform_user WHERE mobile_claim_key=? AND verified_mobile IS NOT NULL FOR UPDATE", mobile);
                    if (priorAccount.isEmpty()) {
                        db.write("INSERT INTO platform_user(verified_mobile,mobile_verified_at,created_at) VALUES(?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))",mobile);
                    }
                    var account =
                            db.one(
                                    "SELECT platform_user_id uid,auth_version,account_status FROM"
                                            + " platform_user WHERE mobile_claim_key=? AND verified_mobile IS NOT NULL FOR UPDATE",
                                    mobile);
                    if (!"active".equals(account.get("account_status")))
                        throw new Fault(403, "ACTION_FORBIDDEN");
                    String user = account.get("uid").toString();
                    var bindings =
                            db.rows(
                                    "SELECT appid,openid FROM wechat_binding WHERE"
                                            + " platform_user_id=? FOR UPDATE",
                                    user);
                    if (!priorAccount.isEmpty() && bindings.isEmpty())
                        throw new Fault(409, "ACCOUNT_BINDING_CONFLICT");
                    boolean exact =
                            bindings.stream()
                                    .anyMatch(
                                            b ->
                                                    app.equals(b.get("appid"))
                                                            && proof.openid()
                                                                    .equals(b.get("openid")));
                    boolean otherHere =
                            bindings.stream()
                                    .anyMatch(
                                            b ->
                                                    app.equals(b.get("appid"))
                                                            && !proof.openid()
                                                                    .equals(b.get("openid")));
                    boolean verifiedGroup =
                            proof.unionid() != null
                                    && !db.rows(
                                                    """
SELECT 1 FROM auth_wechat_group WHERE open_platform_namespace=? AND unionid_digest=? AND platform_user_id=?
AND group_state='active' FOR UPDATE
""",
                                                    ns,
                                                    unionDigest(ns, proof.unionid()),
                                                    user)
                                            .isEmpty();
                    // Legacy records belong to their original issuer. A phone challenge is not
                    // evidence that another app's OpenID is this person. Never erase legacy links.
                    boolean hasLegacy = bindings.stream().anyMatch(b -> !app.equals(b.get("appid")));
                    if (!exact && hasLegacy && (otherHere || !verifiedGroup))
                        throw new Fault(409, "ACCOUNT_BINDING_CONFLICT");
                    if (!exact && !bindings.isEmpty() && (otherHere || !verifiedGroup)) {
                        restricted.renew(row);
                        return restricted.rebindChallenge(row,user,account.get("auth_version"),code);
                    }
                    if (!exact) {
                        db.write(
                                "INSERT INTO wechat_binding(appid,openid,platform_user_id,bound_at)"
                                        + " VALUES(?,?,?,UTC_TIMESTAMP(3))",
                                app,
                                proof.openid(),
                                user);
                        db.write(
                                """
INSERT INTO audit_log(actor_type,actor_id,action_key,object_type,object_id,new_state,
    related_request_id,audit_created_at)
VALUES('customer',?,'auth.bind','platform_user',?,JSON_OBJECT('audience',?,'mobile_verified',TRUE),?,UTC_TIMESTAMP(3))
""",
                                user,
                                user,
                                aud,
                                requestId);
                    }
                    linkGroup(ns, proof, user, app, !exact);
                    db.write(
                            "UPDATE platform_user SET mobile_verified_at=UTC_TIMESTAMP(3) WHERE"
                                + " platform_user_id=?",
                            user);
                    restricted.revokeIdentity(row);
                    return sessions.issue(app, aud, user);
                });
    }

    /** Direct entry proves only control of the current WeChat identity, not ownership of a phone. */
    public Map<String,Object> enterPhone(String authorization,String raw,String ip,String hint,String requestId) {
        String token=Sessions.bearer(authorization);
        RestrictedSessions.customerHint(hint);
        traffic.limit("enter-ip",ip,15,60,true);
        String mobile=normalizeEnteredMobile(raw);
        var seen=restricted.find(token,false,false);
        if(seen==null) throw new Fault(401,"SESSION_REVOKED");
        String app=seen.get("appid").toString();
        if(!wx.app("customer").equals(app)) throw Fault.invalidProof();
        // Unlike per-ticket budgets this survives logout, re-exchange and simultaneous sessions.
        traffic.limit("enter-identity",Secrets.b64((byte[])seen.get("identity_digest")),5,900,true);
        return tx.execute(status->{
            appNamespace(app,"customer"); // serialize the trusted issuer and all binding writers
            var row=restricted.find(token,false,true);
            if(row==null) throw new Fault(401,"SESSION_REVOKED");
            var proof=restricted.proof(row);
            if(!db.rows("SELECT 1 FROM wechat_binding WHERE appid=? AND openid=? FOR UPDATE",app,proof.openid()).isEmpty())
                throw new Fault(409,"ACCOUNT_BINDING_CONFLICT");
            if(!db.rows("SELECT 1 FROM platform_user WHERE mobile_claim_key=? FOR UPDATE",mobile).isEmpty())
                throw new Fault(409,"MOBILE_UNAVAILABLE");
            try {
                db.write("INSERT INTO platform_user(self_reported_mobile,created_at) VALUES(?,UTC_TIMESTAMP(3))",mobile);
            } catch (org.springframework.dao.DuplicateKeyException e) {
                throw new Fault(409,"MOBILE_UNAVAILABLE");
            }
            String user=db.lastId();
            db.write("INSERT INTO wechat_binding(appid,openid,platform_user_id,bound_at) VALUES(?,?,?,UTC_TIMESTAMP(3))",
                    app,proof.openid(),user);
            // No grouping, membership lookup, store contact matching, or outbound communication.
            auditMobile(user,"auth.mobile_entered",false,requestId);
            restricted.revokeIdentity(row);
            return sessions.issue(app,"customer",user);
        });
    }

    static String normalizeEnteredMobile(String raw) {
        if(raw==null || !raw.matches("(?:[+]86)?1[3-9][0-9]{9}"))throw Fault.bad();
        return raw.startsWith("+86") ? raw : "+86"+raw;
    }

    private void auditMobile(String user,String action,boolean verified,String requestId) {
        db.write("""
INSERT INTO audit_log(actor_type,actor_id,action_key,object_type,object_id,new_state,related_request_id,audit_created_at)
VALUES('customer',?,?,'platform_user',?,JSON_OBJECT('phone_status',?),?,UTC_TIMESTAMP(3))
""",user,action,user,verified?"verified":"self_reported",requestId);
    }

    /** Upgrade only the caller's own existing reservation, never change or transfer a number. */
    public Map<String,Object> verifyEnteredPhone(String authorization,String code,String ip,String hint,String requestId) {
        traffic.limit("phone-ip",ip,15,60,true);
        var before=tx.execute(s->sessions.require(authorization,hint,"customer"));
        if(!before.selfReported()) throw new Fault(409,"STATE_CONFLICT");
        traffic.limit("verify-entered-user",before.user(),5,300,true);
        String app=wx.app("customer"),mobile=wx.phone("customer",app,code);
        return tx.execute(status->{
            appNamespace(app,"customer");
            var actor=sessions.require(authorization,hint,"customer",Sessions.Lock.USER);
            if(!before.user().equals(actor.user()) || !actor.selfReported())throw new Fault(409,"STATE_CONFLICT");
            int changed=db.write("UPDATE platform_user SET verified_mobile=?,mobile_verified_at=UTC_TIMESTAMP(3),"
                    +"self_reported_mobile=NULL,auth_version=auth_version+1 WHERE platform_user_id=? AND self_reported_mobile=?",
                    mobile,actor.user(),mobile);
            if(changed!=1)throw new Fault(409,"ACCOUNT_BINDING_CONFLICT");
            auditMobile(actor.user(),"auth.mobile_verified",true,requestId);
            return sessions.issue(app,"customer",actor.user());
        });
    }

    public Map<String, Object> rebind(
            String authorization,
            String hint,
            String ip,
            JsonNode input,
            String key,
            String request) {
        fields(input, "confirmed");
        if (!input.path("confirmed").isBoolean()
                || !input.path("confirmed").booleanValue()
                || key == null
                || !key.matches("[A-Za-z0-9][A-Za-z0-9._:-]{7,127}")) throw Fault.bad();
        String token = Sessions.bearer(authorization);
        traffic.limit("rebind-ip", ip, 15, 60, true);
        var observed = restricted.find(token,true,false);
        if (observed==null) throw Fault.invalidProof();
        RestrictedSessions.customerHint(hint);
        String app = observed.get("appid").toString(), aud = "customer";
        if (!app.equals(wx.app(aud))) throw Fault.invalidProof();
        return tx.execute(
                status -> {
                    byte[] issuer = appNamespace(app,aud);
                    var row = restricted.find(token,true,true);
                    if(row==null)throw Fault.invalidProof();
                    String user = row.get("target_platform_user_id").toString();
                    var account =
                            db.one(
                                    "SELECT auth_version,account_status FROM platform_user WHERE"
                                            + " platform_user_id=? FOR UPDATE",
                                    user);
                    if (!"active".equals(account.get("account_status"))
                            || !Objects.equals(
                                    account.get("auth_version"), row.get("expected_auth_version")))
                        throw Fault.invalidProof();
                    var proof = restricted.proof(row);
                    var bindings =
                            db.rows(
                                    """
SELECT b.appid,b.openid,g.open_platform_namespace,g.wechat_group_id
FROM wechat_binding b LEFT JOIN auth_wechat_binding_group g ON g.appid=b.appid AND g.openid=b.openid
WHERE b.platform_user_id=? ORDER BY b.appid FOR UPDATE
""",
                                    user);
                    if (bindings.isEmpty()
                            || !db.rows(
                                            "SELECT platform_user_id FROM wechat_binding WHERE"
                                                    + " appid=? AND openid=? FOR UPDATE",
                                            app,
                                            proof.openid())
                                    .isEmpty()) throw new Fault(409, "ACCOUNT_BINDING_CONFLICT");
                    boolean crossesApps =
                            bindings.stream().anyMatch(b -> !app.equals(b.get("appid")));
                    // Another application binding might have arrived after the challenge.
                    if (crossesApps) throw new Fault(409, "ACCOUNT_BINDING_CONFLICT");
                    byte[] digest =
                            proof.unionid() == null ? null : unionDigest(issuer, proof.unionid());
                    if (digest != null
                            && !db.rows(
                                            """
SELECT 1 FROM auth_wechat_group WHERE open_platform_namespace=? AND unionid_digest=? FOR UPDATE
""",
                                            issuer,
                                            digest)
                                    .isEmpty()) throw new Fault(409, "ACCOUNT_BINDING_CONFLICT");
                    db.write(
                            "DELETE FROM auth_wechat_binding_group WHERE platform_user_id=?", user);
                    db.write(
                            """
UPDATE auth_wechat_group SET group_state='revoked',revoked_at=UTC_TIMESTAMP(3)
WHERE platform_user_id=? AND group_state='active'
""",
                            user);
                    db.write("DELETE FROM wechat_binding WHERE platform_user_id=?", user);
                    db.write(
                            "INSERT INTO wechat_binding(appid,openid,platform_user_id,bound_at)"
                                    + " VALUES(?,?,?,UTC_TIMESTAMP(3))",
                            app,
                            proof.openid(),
                            user);
                    linkGroup(issuer, proof, user, app, true);
                    db.write(
                            "UPDATE platform_user SET"
                                + " auth_version=auth_version+1,mobile_verified_at=UTC_TIMESTAMP(3)"
                                + " WHERE platform_user_id=?",
                            user);
                    restricted.revokeIdentity(row);
                    db.write(
                            """
INSERT INTO audit_log(actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,related_request_id,audit_created_at)
VALUES('customer',?,'auth.rebind','platform_user',?,
    JSON_OBJECT('auth_version',CAST(? AS CHAR)),JSON_OBJECT('auth_version',CAST(? + 1 AS CHAR)),?,UTC_TIMESTAMP(3))
""",
                            user,
                            user,
                            account.get("auth_version"),
                            account.get("auth_version"),
                            request);
                    return sessions.issue(app, aud, user);
                });
    }

    public void cancelRebind(String authorization,String hint,JsonNode input) {
        fields(input,"challenge_token");
        String challenge=text(input,"challenge_token",43);
        if(!challenge.matches("[A-Za-z0-9_-]{43}"))throw Fault.bad();
        String token=Sessions.bearer(authorization);
        tx.executeWithoutResult(status -> restricted.cancelRebind(token,hint,challenge));
    }

    @org.springframework.scheduling.annotation.Scheduled(fixedDelay = 60_000)
    public void clearExpiredChallenges() {
        tx.executeWithoutResult(
                ignored -> {
                    restricted.cleanup();
                    db.write(
                            "DELETE FROM auth_wechat_challenge WHERE challenge_kind='rebind' AND"
                                + " expires_at<=UTC_TIMESTAMP(3) ORDER BY expires_at LIMIT 500");
                    db.write(
                            """
DELETE FROM auth_wechat_challenge WHERE wechat_challenge_id IN (
  SELECT expired.wechat_challenge_id FROM (
    SELECT parent.wechat_challenge_id FROM auth_wechat_challenge parent
    LEFT JOIN auth_wechat_challenge child ON child.parent_challenge_id=parent.wechat_challenge_id
    WHERE parent.challenge_kind='phone' AND parent.expires_at<=UTC_TIMESTAMP(3)
      AND child.wechat_challenge_id IS NULL ORDER BY parent.expires_at LIMIT 500
  ) expired)
""");
                });
    }
}
