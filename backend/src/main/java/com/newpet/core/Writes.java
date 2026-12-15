package com.newpet.core;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.auth.Secrets;
import com.newpet.auth.Sessions;

import org.springframework.stereotype.Component;

import java.security.MessageDigest;
import java.util.*;
import java.util.function.Supplier;

@Component
public class Writes {
    public record CanonicalRequest(Object value, JsonNode original, Object previous) {
        public CanonicalRequest(Object value, JsonNode original) {
            this(value, original, null);
        }

        // Rebuild the exact pre-upgrade projection, not another request. Only padding can
        // differ; dates, amounts and all other fields keep their canonical representations.
        private static String legacyPadding(JsonNode input, String field) {
            if (!input.hasNonNull(field)) return null;
            String now = Data.reason(input, field);
            String old = input.get(field).textValue().strip();
            return old.isEmpty() || old.equals(now) ? null : old;
        }

        public static CanonicalRequest withReason(ObjectNode value, JsonNode input, String field) {
            String old = legacyPadding(input, field);
            return new CanonicalRequest(value, input, old == null ? null : value.deepCopy().put(field, old));
        }

        public static CanonicalRequest withAudit(
                Map<String, Object> value, JsonNode input, String canonicalField) {
            String old = legacyPadding(input, "audit_reason");
            if (old == null) return new CanonicalRequest(value, input);
            var prior = new LinkedHashMap<>(value);
            prior.put(canonicalField, old);
            return new CanonicalRequest(value, input, prior);
        }

        // Routes that never stored raw hashes must not acquire that fallback on upgrade.
        public CanonicalRequest canonicalOnly() {
            return new CanonicalRequest(value, null, previous);
        }
    }

    private final Data db;

    Writes(Data db) {
        this.db = db;
    }

    public static void validateKey(String key) {
        if (key == null || !key.matches("[A-Za-z0-9][A-Za-z0-9._:-]{7,127}")) throw Fault.bad();
    }

    /** Closed posting mode may return a completed immutable staff receipt, never start a write.
     * Caller must already have verified current staff identity and authorized the original object. */
    public Optional<Map<String,Object>> readOnlyStaffReplay(Sessions.Actor actor,String store,String action,
            String target,String key,com.fasterxml.jackson.databind.JsonNode input) {
        validateKey(key);
        if (!"staff".equals(actor.audience()) || !Objects.equals(store,actor.store())) throw Fault.missing();
        var receipts = db.rows("""
SELECT request_hash,result_object_id FROM idempotency_record
WHERE scope_kind='store' AND scope_id=? AND actor_kind='staff' AND actor_id=?
 AND action_key=? AND idempotency_key=? AND record_state='completed'
 AND result_object_type='audit_log' AND result_code='OK'
""",store,actor.staff(),action+"."+target,key);
        if(receipts.isEmpty()) return Optional.empty();
        var r=receipts.getFirst();
        if(!MessageDigest.isEqual(digest(input),(byte[])r.get("request_hash")))
            throw new Fault(409,"IDEMPOTENCY_CONFLICT");
        var audit=db.one("""
SELECT new_state FROM audit_log WHERE audit_log_id=? AND actor_id=? AND store_id=?
 AND action_key=? AND object_id=?
""",r.get("result_object_id"),actor.staff(),store,action,target);
        return Optional.of(db.json.convertValue(db.decode(audit.get("new_state")),
                new com.fasterxml.jackson.core.type.TypeReference<Map<String,Object>>() {}));
    }

    /** D actions are scoped to the original request/recharge, but their audit object is
     * the new immutable refund fact. The caller still proves that fact belongs to the
     * currently authorized original object before returning its saved response. */
    public Optional<Map<String,Object>> readOnlyDerivedStaffReplay(Sessions.Actor actor,String store,
            String action,String target,String key,CanonicalRequest input,
            String objectType, java.util.function.BiPredicate<String,Map<String,Object>> proof) {
        validateKey(key);
        if (!"staff".equals(actor.audience()) || !Objects.equals(store,actor.store())) throw Fault.missing();
        var saved=db.rows("""
                SELECT request_hash,result_object_id FROM idempotency_record
                WHERE scope_kind='store' AND scope_id=? AND actor_kind='staff' AND actor_id=?
                  AND action_key=? AND idempotency_key=? AND record_state='completed'
                  AND result_object_type='audit_log' AND result_code='OK'
                """,store,actor.staff(),action+"."+target,key);
        if (saved.isEmpty()) return Optional.empty();
        var row=saved.getFirst();
        if (!matches(input, digest(input.value()), (byte[])row.get("request_hash")))
            throw new Fault(409,"IDEMPOTENCY_CONFLICT");
        var audit=db.rows("""
                SELECT CAST(object_id AS CHAR) object_id,new_state FROM audit_log
                WHERE audit_log_id=? AND actor_id=? AND store_id=? AND action_key=? AND object_type=?
                """,row.get("result_object_id"),actor.staff(),store,action,objectType);
        if (audit.isEmpty()||audit.getFirst().get("new_state")==null) return Optional.empty();
        var state=db.decode(audit.getFirst().get("new_state"));
        if (!state.isObject()) return Optional.empty();
        Map<String,Object> result=db.json.convertValue(state,
                new com.fasterxml.jackson.core.type.TypeReference<Map<String,Object>>(){});
        String fact=(String)audit.getFirst().get("object_id");
        return proof.test(fact,result) ? Optional.of(result) : Optional.empty();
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
                                ((Map<?, ?>) canonical(input)).get("appointment_version"))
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
        validateKey(key);
        boolean staff = actor.audience().equals("staff");
        Object actorId = staff ? actor.staff() : actor.user(),
                scopeId = store == null ? actor.user() : store;
        String scope = store == null ? "user" : "store", kind = staff ? "staff" : "customer";
        String auditActor = staff && "merchant_owner".equals(actor.role()) ? "owner" : kind;
        String actionScope = target == null ? action : action + "." + target;
        byte[] hash = digest(canonical(input));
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
        if (!matches(input, hash, recordedHash))
            throw new Fault(409, "IDEMPOTENCY_CONFLICT");
        if ("completed".equals(receipt.get("record_state"))) {
            boolean noop = "NOOP".equals(receipt.get("result_code"));
            if (noop && !"audit_log".equals(receipt.get("result_object_type")) && unchangedResult != null)
                return unchangedResult.get();
            var audit =
                    db.one(
                            """
SELECT object_id,new_state FROM audit_log
WHERE audit_log_id=? AND actor_id=? AND store_id <=> ? AND action_key=? FOR SHARE
""", receipt.get("result_object_id"), actorId, store, noop ? "idempotency.noop_receipt" : action);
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
        boolean noop = unchangedResult != null && Objects.equals(before, result);
        db.write(
                """
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,
    related_request_id,audit_reason,audit_created_at) VALUES(?,?,?,?,?,?,?,?,?,?,UTC_TIMESTAMP(3))
""",
                store,
                auditActor,
                actorId,
                noop ? "idempotency.noop_receipt" : action,
                objectType,
                id,
                noop || before == null ? null : db.encode(before),
                db.encode(result),
                requestId,
                reason);
        String auditId = db.lastId();
        if (!noop) onSuccess.accept(result);
        db.write(
                """
UPDATE idempotency_record SET record_state='completed',result_object_type='audit_log',result_object_id=?,
    result_code=?,completed_at=UTC_TIMESTAMP(3) WHERE idempotency_record_id=?
""",
                auditId,
                noop ? "NOOP" : "OK",
                receipt.get("idempotency_record_id"));
        return result;
    }

    private static Object canonical(Object input) {
        return input instanceof CanonicalRequest request ? request.value() : input;
    }

    private boolean matches(Object input, byte[] hash, byte[] saved) {
        if (MessageDigest.isEqual(hash, saved)) return true;
        if (!(input instanceof CanonicalRequest request)) return false;
        return (request.original() != null && MessageDigest.isEqual(digest(request.original()), saved))
                || (request.previous() != null && MessageDigest.isEqual(digest(request.previous()), saved));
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
