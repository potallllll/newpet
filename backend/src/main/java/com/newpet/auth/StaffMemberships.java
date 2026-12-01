package com.newpet.auth;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;

@Component
public class StaffMemberships {
    private static final String MEMBER =
            """
SELECT CAST(staff_id AS CHAR) staff_id,staff_display_name,staff_role role_key,staff_status,
  CAST(row_version AS CHAR) row_version FROM staff WHERE store_id=? AND staff_id=?
""";
    private final Data db;
    private final Writes writes;
    private final Pages pages;
    private final Secrets secrets;
    private final WeChat wx;

    StaffMemberships(Data db, Writes writes, Pages pages, Secrets secrets, WeChat wx) {
        this.db = db;
        this.writes = writes;
        this.pages = pages;
        this.secrets = secrets;
        this.wx = wx;
    }

    private Actor identity(Actor actor) {
        return new Actor(actor.user(), "customer", null, null, null);
    }

    private String mobile(String user) {
        return db.one(
                        "SELECT verified_mobile FROM platform_user WHERE platform_user_id=? AND"
                            + " account_status='active'",
                        user)
                .get("verified_mobile")
                .toString();
    }

    private void ensureFree(String user) {
        if (!db.rows(
                                "SELECT platform_user_id FROM active_staff_membership WHERE"
                                    + " platform_user_id=? FOR UPDATE",
                                user)
                        .isEmpty()
                || !db.rows(
                                "SELECT staff_id FROM staff WHERE platform_user_id=? AND"
                                    + " staff_status='disabled' LIMIT 1 FOR UPDATE",
                                user)
                        .isEmpty()) throw new Fault(409, "STATE_CONFLICT");
    }

    private Map<String, Object> role(String store, String staff, String role) {
        return map("store_id", store, "staff_id", staff, "role_key", role);
    }

    private String add(String store, String user, String name, String role) {
        db.write(
                """
INSERT INTO staff(store_id,platform_user_id,staff_role,staff_status,staff_display_name,created_at)
VALUES(?,?,?,'active',?,UTC_TIMESTAMP(3))
""",
                store,
                user,
                role,
                name);
        return db.lastId();
    }

    private void occupy(String user, String store, String staff, String role) {
        db.write(
                "INSERT INTO active_staff_membership(platform_user_id,store_id,staff_id,staff_role)"
                    + " VALUES(?,?,?,?)",
                user,
                store,
                staff,
                role);
    }

    public Map<String, Object> register(Actor actor, JsonNode input, String key, String request) {
        fields(
                input,
                "store_name",
                "store_address",
                "store_front_photo_ref",
                "store_business_license_ref");
        String user = actor.user(),
                name = text(input, "store_name", 100).strip(),
                address = text(input, "store_address", 255).strip();
        return writes.recorded(
                identity(actor),
                null,
                "store.register",
                null,
                key,
                input,
                request,
                null,
                "store",
                null,
                row -> row.get("store_id").toString(),
                () -> {
                    ensureFree(user);
                    String front = checkMedia(user, input, "store_front_photo_ref", "store_front");
                    String license =
                            checkMedia(
                                    user, input, "store_business_license_ref", "business_license");
                    // The unique zero slot exists only within this transaction. The generated store
                    // ID becomes the merchant ID.
                    db.write(
                            """
INSERT INTO store(merchant_id,store_name,store_address,registered_mobile,store_business_hours,
    store_temporary_closures,store_profile_activated_at,created_at)
VALUES(0,?,?,?,JSON_ARRAY(),JSON_ARRAY(),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""",
                            name,
                            address,
                            mobile(user));
                    String store = db.lastId(), staff = add(store, user, "老板", "merchant_owner");
                    db.write(
                            "UPDATE store SET"
                                + " merchant_id=store_id,store_front_photo_ref=?,store_business_license_ref=?"
                                + " WHERE store_id=?",
                            front,
                            license,
                            store);
                    attachStoreMedia(front, store, staff, "store_front");
                    attachStoreMedia(license, store, staff, "business_license");
                    occupy(user, store, staff, "merchant_owner");
                    return role(store, staff, "merchant_owner");
                },
                ignored -> {});
    }

    private String checkMedia(String user, JsonNode input, String field, String purpose) {
        if (!input.has(field)) return null;
        String media = version(input, field);
        db.one(
                """
SELECT private_media_id FROM private_media WHERE private_media_id=? AND scope_kind='user'
  AND owner_user_id=? AND media_purpose=? AND media_state='verified' FOR UPDATE
""",
                media,
                user,
                purpose);
        if (!db.rows("SELECT 1 FROM private_media_attachment WHERE private_media_id=?", media)
                .isEmpty()) throw new Fault(409, "OBJECT_BINDING_CONFLICT");
        return media;
    }

    private void attachStoreMedia(String media, String store, String staff, String purpose) {
        if (media == null) return;
        db.write(
                "UPDATE private_media SET"
                    + " scope_kind='store',scope_id=?,store_id=?,uploaded_by_staff_id=?,owner_user_id=NULL"
                    + " WHERE private_media_id=?",
                store,
                store,
                staff,
                media);
        db.write(
                """
INSERT INTO private_media_attachment(private_media_id,scope_kind,scope_id,media_purpose,resource_kind,resource_id,resource_slot,attached_at)
VALUES(?,'store',?,?,'store',?,?,UTC_TIMESTAMP(3))
""",
                media,
                store,
                purpose,
                store,
                purpose);
    }

    private Map<String, Object> invite(String token, boolean lock) {
        return db.one(
                """
SELECT CAST(i.store_id AS CHAR) store_id,CAST(i.staff_invitation_id AS CHAR) staff_invitation_id,
  i.staff_invitation_expires_at,i.staff_invitation_used_at,t.store_name,t.store_address,t.store_status
FROM staff_invitation i JOIN store t ON t.store_id=i.store_id WHERE i.invite_token_digest=?
"""
                        + (lock ? " FOR UPDATE OF i FOR SHARE OF t" : ""),
                Secrets.digest(token));
    }

    private void validInvite(Map<String, Object> row) {
        if (!"active".equals(row.get("store_status"))
                || row.get("staff_invitation_used_at") != null
                || !Instant.parse(row.get("staff_invitation_expires_at").toString())
                        .isAfter(db.now())) throw new Fault(409, "STATE_CONFLICT");
    }

    private String token(JsonNode input) {
        String token = text(input, "invite_token", 512);
        if (!token.matches("[A-Za-z0-9_-]{43}")) throw Fault.missing();
        return token;
    }

    public Map<String, Object> preview(Actor actor, JsonNode input) {
        fields(input, "invite_token");
        var row = invite(token(input), false);
        validInvite(row);
        return map(
                "store_id",
                row.get("store_id"),
                "store_name",
                row.get("store_name"),
                "store_address",
                row.get("store_address"),
                "staff_invitation_expires_at",
                row.get("staff_invitation_expires_at"),
                "verified_mobile",
                mobile(actor.user()));
    }

    public Map<String, Object> accept(Actor actor, JsonNode input, String key, String request) {
        fields(input, "invite_token", "staff_display_name");
        String token = token(input),
                name = text(input, "staff_display_name", 64).strip(),
                user = actor.user();
        var invitation = invite(token, true);
        String store = invitation.get("store_id").toString(),
                invitationId = invitation.get("staff_invitation_id").toString();
        return writes.recorded(
                identity(actor),
                store,
                "staff_invite.accept",
                invitationId,
                key,
                input,
                request,
                null,
                "staff_invitation",
                null,
                row -> invitationId,
                () -> {
                    validInvite(invitation);
                    try {
                        ensureFree(user);
                    } catch (Fault fault) {
                        throw new Fault(409, "INVITE_INELIGIBLE");
                    }
                    var old =
                            db.rows(
                                    "SELECT CAST(staff_id AS CHAR) staff_id,staff_role,staff_status"
                                        + " FROM staff WHERE store_id=? AND platform_user_id=? FOR"
                                        + " UPDATE",
                                    store,
                                    user);
                    String staff;
                    if (old.isEmpty()) staff = add(store, user, name, "store_staff");
                    else {
                        var history = old.getFirst();
                        if (!"removed".equals(history.get("staff_status"))
                                || !"store_staff".equals(history.get("staff_role")))
                            throw new Fault(409, "INVITE_INELIGIBLE");
                        staff = history.get("staff_id").toString();
                        db.write(
                                """
UPDATE staff SET staff_status='active',staff_display_name=?,row_version=row_version+1,
  staff_session_generation=staff_session_generation+1 WHERE store_id=? AND staff_id=?
""",
                                name,
                                store,
                                staff);
                    }
                    occupy(user, store, staff, "store_staff");
                    if (db.write(
                                    """
UPDATE staff_invitation SET staff_invitation_used_by=?,staff_invitation_used_at=UTC_TIMESTAMP(3)
WHERE staff_invitation_id=? AND staff_invitation_expires_at>UTC_TIMESTAMP(3) AND staff_invitation_used_at IS NULL
""",
                                    user,
                                    invitationId)
                            != 1) throw new Fault(409, "STATE_CONFLICT");
                    db.write(
                            "DELETE FROM invite_replay_secret WHERE staff_invitation_id=?",
                            invitationId);
                    return role(store, staff, "store_staff");
                },
                ignored -> {});
    }

    public Map<String, Object> createInvitation(Actor actor, String key, String request) {
        // Local integration uses a separate, environment-bound wrapping domain. Deployed issuance
        // awaits a configured KMS.
        if (!wx.local()) throw Fault.unavailable();
        String store = actor.store(), creator = actor.staff(), action = "staff_invite.create";
        var result =
                writes.recorded(
                        actor,
                        store,
                        action,
                        null,
                        key,
                        map(),
                        request,
                        null,
                        "staff_invitation",
                        null,
                        row -> row.get("staff_invitation_id").toString(),
                        () -> {
                            String token = secrets.token();
                            Instant now = db.now(), until = now.plus(Duration.ofHours(12));
                            db.write(
                                    """
INSERT INTO staff_invitation(store_id,invite_token_digest,staff_invitation_created_by,created_at,staff_invitation_expires_at)
VALUES(?,?,?,?,?)
""",
                                    store,
                                    Secrets.digest(token),
                                    creator,
                                    utc(now),
                                    utc(until));
                            String invitation = db.lastId();
                            Object receipt =
                                    db.one(
                                                    """
SELECT idempotency_record_id FROM idempotency_record WHERE scope_kind='store' AND scope_id=?
AND actor_kind='staff' AND actor_id=? AND action_key=? AND idempotency_key=? FOR UPDATE
""",
                                                    store,
                                                    creator,
                                                    action,
                                                    key)
                                            .get("idempotency_record_id");
                            String aad = aad(store, creator, invitation, receipt, until);
                            byte[] dek = secrets.random(32);
                            try {
                                byte[] wrapped =
                                        secrets.crypt("local-invite-wrap-key", true, dek, aad);
                                byte[] cipher =
                                        secrets.aes(
                                                dek,
                                                true,
                                                token.getBytes(StandardCharsets.US_ASCII),
                                                aad);
                                db.write(
                                        """
INSERT INTO invite_replay_secret(idempotency_record_id,store_id,creator_staff_id,staff_invitation_id,
  kms_key_ref,wrapped_dek,nonce,ciphertext,sealed_at,replay_until)
VALUES(?,?,?,?,'local-test-wrap-v1',?,?,?,?,?)
""",
                                        receipt,
                                        store,
                                        creator,
                                        invitation,
                                        wrapped,
                                        Arrays.copyOf(cipher, 12),
                                        Arrays.copyOfRange(cipher, 12, cipher.length),
                                        utc(now),
                                        utc(until));
                            } finally {
                                Arrays.fill(dek, (byte) 0);
                            }
                            return map(
                                    "staff_invitation_id",
                                    invitation,
                                    "staff_invitation_expires_at",
                                    until.toString());
                        },
                        ignored -> {});
        String invitation = result.get("staff_invitation_id").toString();
        var rows =
                db.rows(
                        """
SELECT r.idempotency_record_id,r.wrapped_dek,r.nonce,r.ciphertext,r.replay_until
FROM invite_replay_secret r JOIN staff_invitation i ON i.store_id=r.store_id AND i.staff_invitation_id=r.staff_invitation_id
WHERE r.store_id=? AND r.creator_staff_id=? AND r.staff_invitation_id=? AND r.replay_until>UTC_TIMESTAMP(3)
  AND i.staff_invitation_used_at IS NULL AND i.staff_invitation_expires_at>UTC_TIMESTAMP(3)
""",
                        store,
                        creator,
                        invitation);
        if (rows.isEmpty()) throw new Fault(409, "STATE_CONFLICT");
        var secret = rows.getFirst();
        String aad =
                aad(
                        store,
                        creator,
                        invitation,
                        secret.get("idempotency_record_id"),
                        Instant.parse(secret.get("replay_until").toString()));
        byte[] dek =
                secrets.crypt(
                        "local-invite-wrap-key", false, (byte[]) secret.get("wrapped_dek"), aad);
        try {
            byte[] nonce = (byte[]) secret.get("nonce"),
                    encrypted = (byte[]) secret.get("ciphertext");
            byte[] cipher =
                    java.nio.ByteBuffer.allocate(nonce.length + encrypted.length)
                            .put(nonce)
                            .put(encrypted)
                            .array();
            result.put(
                    "invite_token",
                    new String(secrets.aes(dek, false, cipher, aad), StandardCharsets.US_ASCII));
            return result;
        } finally {
            Arrays.fill(dek, (byte) 0);
        }
    }

    private String aad(String store, String creator, String invite, Object receipt, Instant until) {
        return String.join(
                "|",
                "local",
                "staff_invitation",
                "1",
                store,
                creator,
                invite,
                receipt.toString(),
                until.toString());
    }

    @Scheduled(fixedDelay = 60000)
    @Transactional
    public void clearExpiredReplaySecrets() {
        db.write(
                "DELETE FROM invite_replay_secret WHERE replay_until<=UTC_TIMESTAMP(3) ORDER BY"
                    + " replay_until,idempotency_record_id LIMIT 100");
    }

    public Map<String, Object> list(Actor actor, String cursor, int limit) {
        String store = actor.store(), scope = "staff-directory:" + store + ":" + actor.user();
        return pages.page(
                db.rows(
                        """
SELECT CAST(s.staff_id AS CHAR) staff_id,s.staff_display_name,u.verified_mobile,s.staff_status,CAST(s.row_version AS CHAR) row_version
FROM staff s JOIN platform_user u ON u.platform_user_id=s.platform_user_id WHERE s.store_id=?
  AND s.staff_status IN ('active','disabled') AND s.staff_id>?
ORDER BY s.staff_id LIMIT ?
""",
                        store,
                        pages.after(cursor, scope),
                        limit + 1),
                "staff_id",
                limit,
                scope);
    }

    public Map<String, Object> change(
            Actor actor, String staff, String change, JsonNode input, String key, String request) {
        fields(input, "row_version", "audit_reason");
        String store = actor.store(),
                version = version(input, "row_version"),
                reason = reason(input, "audit_reason");
        var person =
                db.one(
                        "SELECT CAST(platform_user_id AS CHAR) user_id FROM staff WHERE store_id=?"
                            + " AND staff_id=?",
                        store,
                        staff);
        if (staff.equals(actor.staff())) throw new Fault(403, "ACTION_FORBIDDEN");
        var user = person.get("user_id");
        db.one(
                "SELECT platform_user_id FROM platform_user WHERE platform_user_id=? FOR UPDATE",
                user);
        var before = db.one(MEMBER + " FOR UPDATE", store, staff);
        return writes.recorded(
                actor,
                store,
                "staff." + change,
                staff,
                key,
                input,
                request,
                reason,
                "staff",
                before,
                row -> staff,
                () -> {
                    if (!version.equals(before.get("row_version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    if (!"store_staff".equals(before.get("role_key")))
                        throw new Fault(403, "ACTION_FORBIDDEN");
                    String state = before.get("staff_status").toString(), next;
                    switch (change) {
                        case "disable" -> {
                            if (!state.equals("active")) throw new Fault(409, "STATE_CONFLICT");
                            next = "disabled";
                        }
                        case "restore" -> {
                            if (!state.equals("disabled")) throw new Fault(409, "STATE_CONFLICT");
                            next = "active";
                        }
                        case "remove" -> {
                            if (state.equals("removed")) throw new Fault(409, "STATE_CONFLICT");
                            next = "removed";
                        }
                        default -> throw Fault.bad();
                    }
                    if (next.equals("active")) {
                        db.one(
                                "SELECT platform_user_id FROM platform_user WHERE"
                                    + " platform_user_id=? AND account_status='active' FOR UPDATE",
                                user);
                        if (!db.rows(
                                        "SELECT 1 FROM active_staff_membership WHERE"
                                            + " platform_user_id=? FOR UPDATE",
                                        user)
                                .isEmpty()) throw new Fault(409, "STATE_CONFLICT");
                        occupy(user.toString(), store, staff, "store_staff");
                    } else
                        db.write(
                                "DELETE FROM active_staff_membership WHERE platform_user_id=? AND"
                                    + " store_id=? AND staff_id=?",
                                user,
                                store,
                                staff);
                    db.write(
                            "UPDATE staff SET"
                                + " staff_status=?,row_version=row_version+1,staff_session_generation=staff_session_generation+1"
                                + " WHERE store_id=? AND staff_id=?",
                            next,
                            store,
                            staff);
                    return db.one(MEMBER, store, staff);
                },
                ignored -> {});
    }

    public Map<String, Object> ownName(Actor actor, JsonNode input, String key, String request) {
        fields(input, "row_version", "audit_reason", "staff_display_name");
        String store = actor.store(),
                staff = actor.staff(),
                name = text(input, "staff_display_name", 64).strip();
        String version = version(input, "row_version"), reason = reason(input, "audit_reason");
        if (key == null || !key.matches("[A-Za-z0-9][A-Za-z0-9._:-]{7,127}")) throw Fault.bad();
        var before = db.one(MEMBER, store, staff);
        if (name.equals(before.get("staff_display_name"))
                && version.equals(before.get("row_version"))) return before;
        return writes.recorded(
                actor,
                store,
                "staff.own_name",
                staff,
                key,
                input,
                request,
                reason,
                "staff",
                before,
                row -> staff,
                () -> {
                    if (!version.equals(before.get("row_version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    db.write(
                            "UPDATE staff SET staff_display_name=?,row_version=row_version+1 WHERE"
                                + " store_id=? AND staff_id=?",
                            name,
                            store,
                            staff);
                    return db.one(MEMBER, store, staff);
                },
                ignored -> {});
    }
}
