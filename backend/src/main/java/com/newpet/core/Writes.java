package com.newpet.core;

import static com.newpet.core.Data.*;

import com.newpet.auth.Secrets;
import com.newpet.auth.Sessions;

import org.springframework.stereotype.Component;

import java.security.MessageDigest;
import java.util.*;
import java.util.function.Supplier;

@Component
public class Writes {
    public record CanonicalRequest(
            Object value, com.fasterxml.jackson.databind.JsonNode original) {}

    private final Data db;

    Writes(Data db) {
        this.db = db;
    }

    public Map<String, Object> once(
            Sessions.Actor actor,
            String store,
            String action,
            String target,
            String key,
            Object input,
            String requestId,
            String reason,
            Supplier<Map<String, Object>> mutation) {
        boolean pet = action.equals("pet.create");
        Object before =
                action.equals("appointment.confirm")
                        ? map(
                                "appointment_status",
                                "pending",
                                "appointment_version",
                                ((Map<?, ?>) input).get("appointment_version"))
                        : null;
        return recorded(
                actor,
                store,
                action,
                target,
                key,
                input,
                requestId,
                reason,
                pet ? "owner_pet" : "appointment",
                before,
                result -> result.get(pet ? "pet_id" : "appointment_id").toString(),
                mutation,
                result -> {
                    if (!pet)
                        event(
                                store,
                                action,
                                result.get("appointment_id").toString(),
                                result.get("appointment_version").toString());
                });
    }

    public Map<String, Object> recorded(
            Sessions.Actor actor,
            String store,
            String action,
            String target,
            String key,
            Object input,
            String requestId,
            String reason,
            String objectType,
            Object before,
            java.util.function.Function<Map<String, Object>, String> objectId,
            Supplier<Map<String, Object>> mutation,
            java.util.function.Consumer<Map<String, Object>> onSuccess) {
        return recorded(
                actor,
                store,
                action,
                target,
                key,
                input,
                requestId,
                reason,
                objectType,
                before,
                objectId,
                null,
                mutation,
                onSuccess);
    }

    public Map<String, Object> recorded(
            Sessions.Actor actor,
            String store,
            String action,
            String target,
            String key,
            Object input,
            String requestId,
            String reason,
            String objectType,
            Object before,
            java.util.function.Function<Map<String, Object>, String> objectId,
            Supplier<Map<String, Object>> unchangedResult,
            Supplier<Map<String, Object>> mutation,
            java.util.function.Consumer<Map<String, Object>> onSuccess) {
        if (key == null || !key.matches("[A-Za-z0-9][A-Za-z0-9._:-]{7,127}")) throw Fault.bad();
        boolean staff = actor.audience().equals("staff");
        Object actorId = staff ? actor.staff() : actor.user(),
                scopeId = store == null ? actor.user() : store;
        String scope = store == null ? "user" : "store", kind = staff ? "staff" : "customer";
        String actionScope = target == null ? action : action + "." + target;
        Object canonical = input instanceof CanonicalRequest request ? request.value() : input;
        byte[] hash = digest(canonical);
        db.write(
                """
INSERT INTO idempotency_record(scope_kind,scope_id,actor_kind,actor_id,action_key,idempotency_key,
    request_hash,record_state,created_at) VALUES(?,?,?,?,?,?,?,'processing',UTC_TIMESTAMP(3))
ON DUPLICATE KEY UPDATE idempotency_record_id=idempotency_record_id
""",
                scope,
                scopeId,
                kind,
                actorId,
                actionScope,
                key,
                hash);
        var receipt =
                db.one(
                        """
SELECT * FROM idempotency_record WHERE scope_kind=? AND scope_id=? AND actor_kind=? AND actor_id=?
  AND action_key=? AND idempotency_key=? FOR UPDATE
""",
                        scope,
                        scopeId,
                        kind,
                        actorId,
                        actionScope,
                        key);
        byte[] recordedHash = (byte[]) receipt.get("request_hash");
        if (!MessageDigest.isEqual(hash, recordedHash)
                && !(input instanceof CanonicalRequest request
                        && MessageDigest.isEqual(digest(request.original()), recordedHash)))
            throw new Fault(409, "IDEMPOTENCY_CONFLICT");
        if ("completed".equals(receipt.get("record_state"))) {
            if (unchangedResult != null && "NOOP".equals(receipt.get("result_code")))
                return unchangedResult.get();
            var audit =
                    db.one(
                            "SELECT object_id,new_state FROM audit_log WHERE audit_log_id=? AND"
                                    + " actor_id=? AND action_key=? FOR SHARE",
                            receipt.get("result_object_id"),
                            actorId,
                            action);
            if (!staff && store != null && objectType.equals("appointment"))
                db.one(
                        """
SELECT a.appointment_id FROM appointment a JOIN store_customer c ON c.store_id=a.store_id AND c.customer_id=a.customer_id
WHERE a.store_id=? AND a.appointment_id=? AND c.platform_user_id=? AND c.binding_state='bound' FOR SHARE
""",
                        store,
                        audit.get("object_id"),
                        actor.user());
            if (store == null && objectType.equals("owner_pet"))
                db.one(
                        "SELECT owner_pet_id FROM owner_pet WHERE owner_pet_id=? AND"
                                + " platform_user_id=? FOR SHARE",
                        audit.get("object_id"),
                        actor.user());
            return db.json.convertValue(
                    db.decode(audit.get("new_state")),
                    new com.fasterxml.jackson.core.type.TypeReference<Map<String, Object>>() {});
        }
        var result = mutation.get();
        String id = objectId.apply(result);
        if (unchangedResult != null && Objects.equals(before, result)) {
            db.write(
                    "UPDATE idempotency_record SET record_state='completed',result_object_type=?,"
                            + "result_object_id=?,result_code='NOOP',completed_at=UTC_TIMESTAMP(3)"
                            + " WHERE idempotency_record_id=?",
                    objectType,
                    id,
                    receipt.get("idempotency_record_id"));
            return result;
        }
        db.write(
                """
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,
    related_request_id,audit_reason,audit_created_at) VALUES(?,?,?,?,?,?,?,?,?,?,UTC_TIMESTAMP(3))
""",
                store,
                staff && "merchant_owner".equals(actor.role()) ? "owner" : kind,
                actorId,
                action,
                objectType,
                id,
                before == null ? null : db.encode(before),
                db.encode(result),
                requestId,
                reason);
        String auditId = db.lastId();
        onSuccess.accept(result);
        db.write(
                """
UPDATE idempotency_record SET record_state='completed',result_object_type='audit_log',result_object_id=?,
    result_code='OK',completed_at=UTC_TIMESTAMP(3) WHERE idempotency_record_id=?
""",
                auditId,
                receipt.get("idempotency_record_id"));
        return result;
    }

    private byte[] digest(Object input) {
        return Secrets.digest(
                input instanceof com.fasterxml.jackson.databind.JsonNode node
                        ? db.requestJson(node)
                        : db.encode(input));
    }

    public void event(String store, String action, String id, String version) {
        db.write(
                """
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,?,?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""",
                store,
                action + ":" + id + ":" + version,
                action,
                id,
                db.encode(map("appointment_id", id, "appointment_version", version)));
    }
}
