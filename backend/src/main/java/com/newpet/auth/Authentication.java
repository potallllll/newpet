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
import java.time.*;
import java.util.*;

@Service
public class Authentication {
    private final Data db;
    private final Sessions sessions;
    private final Secrets secrets;
    private final Traffic traffic;
    private final WeChat wx;
    private final TransactionTemplate tx;

    Authentication(
            Data db,
            Sessions sessions,
            Secrets secrets,
            Traffic traffic,
            WeChat wx,
            TransactionTemplate tx) {
        this.db = db;
        this.sessions = sessions;
        this.secrets = secrets;
        this.traffic = traffic;
        this.wx = wx;
        this.tx = tx;
    }

    public Map<String, Object> exchange(String audience, String code, String ip) {
        String app = wx.app(audience);
        traffic.limit("login-ip", ip, 30, 60, true);
        traffic.limit("login-app", app, 300, 60, true);
        var proof = wx.exchange(audience, app, code);
        return tx.execute(
                status -> {
                    var ns = appNamespace(app, audience);
                    var binding =
                            db.rows(
                                    "SELECT platform_user_id FROM wechat_binding WHERE appid=? AND"
                                            + " openid=? FOR UPDATE",
                                    app,
                                    proof.openid());
                    if (!binding.isEmpty()) {
                        String user = binding.getFirst().get("platform_user_id").toString();
                        linkGroup(ns, proof, user, app, false);
                        return sessions.issue(app, audience, user);
                    }
                    return challenge(
                            app,
                            "phone",
                            null,
                            null,
                            null,
                            challengeProof(proof));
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
                        "SELECT open_platform_namespace ns FROM auth_wechat_app WHERE appid=? AND"
                                + " app_audience=? AND enabled FOR UPDATE",
                        app,
                        aud);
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

    private String aad(String token, String app, String kind, Instant end) {
        return Secrets.b64(Secrets.digest(token))
                + "|"
                + app
                + "|"
                + kind
                + "|"
                + Secrets.b64(secrets.epoch)
                + "|"
                + end;
    }

    private Map<String, Object> challenge(
            String app,
            String kind,
            Object parent,
            Object target,
            Object version,
            Map<String, Object> ctx) {
        Instant start = db.now(), end = start.plusSeconds(kind.equals("phone") ? 300 : 180);
        String token = secrets.token();
        byte[] sealed =
                secrets.crypt(
                        true,
                        db.encode(ctx).getBytes(StandardCharsets.UTF_8),
                        aad(token, app, kind, end));
        db.write(
                """
INSERT INTO auth_wechat_challenge(challenge_token_digest,appid,session_epoch,challenge_kind,
  parent_challenge_id,target_platform_user_id,expected_auth_version,seal_key_ref,sealed_context,issued_at,expires_at)
VALUES(?,?,?,?,?,?,?,'v1',?,?,?)
""",
                Secrets.digest(token),
                app,
                secrets.epoch,
                kind,
                parent,
                target,
                version,
                sealed,
                utc(start),
                utc(end));
        return map(
                "state",
                kind.equals("phone") ? "mobile_required" : "rebind_required",
                "challenge_token",
                token,
                "expires_at",
                end.toString());
    }

    private Map<String, Object> pending(String token, boolean lock) {
        var rows =
                db.rows(
                        """
SELECT ch.wechat_challenge_id id,ch.appid,app.app_audience audience,ch.expires_at,ch.sealed_context
FROM auth_wechat_challenge ch JOIN auth_wechat_app app ON app.appid=ch.appid AND app.enabled
WHERE ch.challenge_token_digest=? AND ch.session_epoch=? AND ch.challenge_kind='phone'
AND ch.consumed_at IS NULL AND ch.expires_at>UTC_TIMESTAMP(3)
"""
                                + (lock ? " FOR UPDATE" : ""),
                        Secrets.digest(token),
                        secrets.epoch);
        if (rows.isEmpty()) throw Fault.invalidProof();
        return rows.getFirst();
    }

    public Map<String, Object> phone(
            String authorization, String code, String ip, String hint, String requestId) {
        String token = Sessions.bearer(authorization);
        traffic.limit("phone-ip", ip, 15, 60, true);
        traffic.limit("challenge", token, 5, 300, true);
        var observed = pending(token, false);
        String app = observed.get("appid").toString(), aud = observed.get("audience").toString();
        if ((hint != null && !hint.equals(aud)) || !wx.app(aud).equals(app))
            throw Fault.invalidProof();
        String mobile = wx.phone(aud, app, code);
        traffic.limit("verified-mobile", mobile, 5, 900, true);
        return tx.execute(
                status -> {
                    byte[] ns = appNamespace(app, aud);
                    var row = pending(token, true);
                    var plain =
                            secrets.crypt(
                                    false,
                                    (byte[]) row.get("sealed_context"),
                                    aad(
                                            token,
                                            app,
                                            "phone",
                                            Instant.parse(row.get("expires_at").toString())));
                    JsonNode ctx = db.decode(new String(plain, StandardCharsets.UTF_8));
                    var proof = proofInChallenge(ctx);
                    int used =
                            db.write(
                                    """
UPDATE auth_wechat_challenge SET sealed_context=NULL,seal_key_ref=NULL,consumed_at=UTC_TIMESTAMP(3)
WHERE wechat_challenge_id=? AND consumed_at IS NULL AND expires_at>UTC_TIMESTAMP(3)
""",
                                    row.get("id"));
                    if (used != 1) throw Fault.invalidProof();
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
                    db.write(
                            """
INSERT INTO platform_user(verified_mobile,mobile_verified_at,created_at) VALUES(?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
ON DUPLICATE KEY UPDATE platform_user_id=platform_user_id
""",
                            mobile);
                    var account =
                            db.one(
                                    "SELECT platform_user_id uid,auth_version,account_status FROM"
                                            + " platform_user WHERE verified_mobile=? FOR UPDATE",
                                    mobile);
                    if (!"active".equals(account.get("account_status")))
                        throw new Fault(403, "ACTION_FORBIDDEN");
                    String user = account.get("uid").toString();
                    var bindings =
                            db.rows(
                                    "SELECT appid,openid FROM wechat_binding WHERE"
                                            + " platform_user_id=? FOR UPDATE",
                                    user);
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
                    if (!exact && !bindings.isEmpty() && (otherHere || !verifiedGroup)) {
                        var rebindProof = challengeProof(proof);
                        rebindProof.put("proof_digest", secrets.tag("phone-proof", code));
                        return challenge(
                                app,
                                "rebind",
                                row.get("id"),
                                user,
                                account.get("auth_version"),
                                rebindProof);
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
                    return sessions.issue(app, aud, user);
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
        var observed =
                db.rows(
                        """
SELECT ch.appid,app.app_audience FROM auth_wechat_challenge ch
  JOIN auth_wechat_app app ON app.appid=ch.appid AND app.enabled
WHERE ch.challenge_token_digest=? AND ch.challenge_kind='rebind' AND ch.consumed_at IS NULL
  AND ch.session_epoch=? AND ch.expires_at>UTC_TIMESTAMP(3)
""",
                        Secrets.digest(token),
                        secrets.epoch);
        if (observed.isEmpty()) throw Fault.invalidProof();
        String app = observed.getFirst().get("appid").toString(),
                aud = observed.getFirst().get("app_audience").toString();
        if ((hint != null && !hint.equals(aud)) || !app.equals(wx.app(aud)))
            throw Fault.invalidProof();
        return tx.execute(
                status -> {
                    byte[] issuer = appNamespace(app, aud);
                    var pending =
                            db.rows(
                                    """
SELECT wechat_challenge_id,target_platform_user_id,expected_auth_version,expires_at,sealed_context
FROM auth_wechat_challenge WHERE challenge_token_digest=? AND appid=? AND session_epoch=?
  AND challenge_kind='rebind' AND consumed_at IS NULL AND expires_at>UTC_TIMESTAMP(3) FOR UPDATE
""",
                                    Secrets.digest(token),
                                    app,
                                    secrets.epoch);
                    if (pending.isEmpty()) throw Fault.invalidProof();
                    var row = pending.getFirst();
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
                    Instant expires = Instant.parse(row.get("expires_at").toString());
                    String plain =
                            new String(
                                    secrets.crypt(
                                            false,
                                            (byte[]) row.get("sealed_context"),
                                            aad(token, app, "rebind", expires)),
                                    StandardCharsets.UTF_8);
                    JsonNode ctx = db.decode(plain);
                    if (!ctx.path("proof_digest").isTextual()) throw Fault.invalidProof();
                    var proof = proofInChallenge(ctx);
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
                    if (crossesApps
                            && (proof.unionid() == null
                                    || bindings.stream()
                                            .anyMatch(
                                                    b ->
                                                            !Arrays.equals(
                                                                            issuer,
                                                                            (byte[])
                                                                                    b.get(
                                                                                            "open_platform_namespace"))
                                                                    || b.get("wechat_group_id")
                                                                            == null)
                                    || bindings.stream()
                                                    .map(b -> b.get("wechat_group_id"))
                                                    .distinct()
                                                    .count()
                                            != 1)) throw new Fault(409, "ACCOUNT_BINDING_CONFLICT");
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
                    if (db.write(
                                    """
UPDATE auth_wechat_challenge SET consumed_at=UTC_TIMESTAMP(3),seal_key_ref=NULL,sealed_context=NULL
WHERE wechat_challenge_id=? AND consumed_at IS NULL AND expires_at>UTC_TIMESTAMP(3)
""",
                                    row.get("wechat_challenge_id"))
                            != 1) throw Fault.invalidProof();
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

    @org.springframework.scheduling.annotation.Scheduled(fixedDelay = 60_000)
    public void clearExpiredChallenges() {
        tx.executeWithoutResult(
                ignored -> {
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
