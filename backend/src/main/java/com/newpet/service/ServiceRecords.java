package com.newpet.service;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import org.springframework.stereotype.Component;
import java.util.*;

@Component
public class ServiceRecords {
    private final Data db;
    private final Writes writes;

    private final com.newpet.media.TrustedMediaBindings trustedMedia;
    ServiceRecords(Data db, Writes writes,com.newpet.media.TrustedMediaBindings trustedMedia) {
        this.trustedMedia=trustedMedia;
        this.db = db;
        this.writes = writes;
    }

    public List<String> appointmentLinks(String store, String appointment, String user) {
        return relatedLinks(store, appointment, user, "o.appointment_id");
    }

    public List<String> orderLinks(String store, String order, String user) {
        return relatedLinks(store, order, user, "o.order_id");
    }

    private List<String> relatedLinks(String store, String target, String user, String key) {
        String path = user == null ? "/api/v1/staff" : "/api/v1/customer/stores/" + store;
        var args = new ArrayList<Object>(List.of(store, target));
        String owner = "";
        if (user != null) {
            owner =
                    " AND c.platform_user_id=? AND c.binding_state='bound' AND"
                        + " p.owner_platform_user_id=c.platform_user_id";
            args.add(user);
        }
        return db
                .rows(
                        """
SELECT r.service_record_id FROM consumption_order o JOIN service_record r ON r.store_id=o.store_id AND r.order_id=o.order_id
JOIN store_customer c ON c.store_id=o.store_id AND c.customer_id=o.customer_id
JOIN store_pet p ON p.store_id=o.store_id AND p.customer_id=o.customer_id AND p.store_pet_id=r.store_pet_id
WHERE o.store_id=? AND %s=?
"""
                                .formatted(key)
                                + owner
                                + " ORDER BY r.order_item_id",
                        args.toArray())
                .stream()
                .map(
                        row ->
                                "<"
                                        + path
                                        + "/service-records/"
                                        + row.get("service_record_id")
                                        + ">; rel=\"related\"")
                .toList();
    }

    private List<Map<String, Object>> photos(String store, String service) {
        return db.rows(
                """
SELECT sm.comparison_group,sm.media_side media_stage,CAST(m.private_media_id AS CHAR) media_asset_ref
FROM service_media sm JOIN private_media_attachment a ON a.scope_kind='store' AND a.scope_id=sm.store_id
  AND a.resource_kind='service_record' AND a.resource_id=sm.service_record_id AND a.media_purpose='service_photo'
  AND a.resource_slot=CONCAT(sm.comparison_group,':',sm.media_side) AND a.detached_at IS NULL
JOIN private_media m ON m.private_media_id=a.private_media_id AND m.media_state='verified'
  AND sm.media_ref=CAST(m.private_media_id AS CHAR)
WHERE sm.store_id=? AND sm.service_record_id=? ORDER BY sm.comparison_group,sm.media_side
""",
                store,
                service);
    }

    public Map<String, Object> staff(String store, String service) {
        var row =
                db.one(
                        """
SELECT CAST(r.service_record_id AS CHAR) service_record_id,CAST(r.order_id AS CHAR) order_id,
  CAST(r.order_item_id AS CHAR) order_item_id,CAST(r.store_pet_id AS CHAR) pet_id,r.service_type,
  r.service_internal_status,CAST(r.service_record_version AS CHAR) service_record_version,
  r.service_started_at,r.service_completed_at,r.service_summary,CAST(o.order_amount_version AS CHAR) order_amount_version,
  r.start_check,r.completion_check
FROM service_record r JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
WHERE r.store_id=? AND r.service_record_id=?
""",
                        store,
                        service);
        Object pre = row.remove("start_check"), post = row.remove("completion_check");
        var check = post == null ? null : db.decode(post);
        row.put("pre_service_check_items", pre == null ? null : db.decode(pre));
        row.put(
                "post_service_has_new_abnormality",
                check == null ? null : check.get("post_service_has_new_abnormality"));
        row.put("new_abnormality_note", check == null ? null : check.get("new_abnormality_note"));
        row.put("media", photos(store, service));
        return row;
    }

    public Map<String, Object> own(String user, String store, String service) {
        var row =
                db.one(
                        """
SELECT CAST(r.service_record_id AS CHAR) service_record_id,CAST(r.order_id AS CHAR) order_id,
  CAST(p.owner_pet_id AS CHAR) pet_id,r.service_type,
  IF(r.service_internal_status='not_started','pending',r.service_internal_status) service_customer_status,
  IF(r.service_internal_status='completed',CAST(r.result_revision AS CHAR),NULL) service_result_version,
  IF(r.service_internal_status='completed',r.service_summary,NULL) service_summary,
  r.result_revision, r.viewed_result_revision
FROM service_record r JOIN consumption_order o ON r.store_id=o.store_id AND r.order_id=o.order_id
JOIN store_customer c ON o.store_id=c.store_id AND o.customer_id=c.customer_id
JOIN store_pet p ON p.store_pet_id=r.store_pet_id AND p.store_id=c.store_id AND p.customer_id=c.customer_id
WHERE r.store_id=? AND r.service_record_id=? AND c.platform_user_id=? AND c.binding_state='bound'
  AND p.owner_platform_user_id=c.platform_user_id
""",
                        store,
                        service,
                        user);
        long version = ((Number) row.remove("result_revision")).longValue();
        boolean previouslyCompleted = version > 0;
        Object viewed = row.remove("viewed_result_revision");
        row.put("service_result_viewed", "completed".equals(row.get("service_customer_status"))
                && previouslyCompleted && viewed instanceof Number n && n.longValue() == version);
        var status = row.get("service_customer_status");
        var media = Set.of("in_progress", "completed").contains(status)
                ? photos(store, service) : List.<Map<String, Object>>of();
        if (previouslyCompleted && "in_progress".equals(status))
            media = media.stream().filter(photo -> "before".equals(photo.get("media_stage"))).toList();
        row.put("media", media);
        return row;
    }

    public Map<String, Object> transition(
            Actor actor,
            String service,
            JsonNode input,
            String key,
            String request,
            boolean start) {
        if (start)
            fields(
                    input,
                    "service_record_version",
                    "appointment_version",
                    "pre_service_check_items");
        else
            fields(
                    input,
                    "service_record_version",
                    "post_service_has_new_abnormality",
                    "new_abnormality_note",
                    "service_summary",
                    "media");
        String store = actor.store(), version = id(text(input, "service_record_version", 20));
        // All pets on an appointment lock its parent first, then their individual service row.
        var context =
                db.one(
                        """
SELECT o.appointment_id,CAST(o.order_id AS CHAR) order_id,CAST(o.customer_id AS CHAR) customer_id FROM service_record r JOIN consumption_order o
  ON o.store_id=r.store_id AND o.order_id=r.order_id WHERE r.store_id=? AND r.service_record_id=?
""",
                        store,
                        service);
        Object appt = context.get("appointment_id");
        var parent =
                appt == null
                        ? null
                        : db.one(
                                """
SELECT appointment_status,CAST(appointment_version AS CHAR) version FROM appointment
WHERE store_id=? AND appointment_id=? FOR UPDATE
""",
                                store,
                                appt);
        db.one("SELECT order_id FROM consumption_order WHERE store_id=? AND order_id=? FOR UPDATE",
                store, context.get("order_id"));
        lock(store, service);
        var before = staff(store, service);
        String action = start ? "service.start" : "service.complete";
        var photos =
                start ? List.<ServiceChecks.Photo>of() : ServiceChecks.photos(input.get("media"));
        com.fasterxml.jackson.databind.node.ObjectNode normalized = input.deepCopy();
        if (!start) {
            for (String field : List.of("new_abnormality_note", "service_summary"))
                if (!input.hasNonNull(field)) normalized.remove(field);
            var media = normalized.putArray("media");
            for (var photo : photos)
                media.addObject()
                        .put("comparison_group", photo.group())
                        .put("media_stage", photo.stage())
                        .put("media_asset_ref", photo.asset());
        }
        var response =
                writes.recorded(
                        actor,
                        store,
                        action,
                        service,
                        key,
                        new Writes.CanonicalRequest(normalized, input),
                        request,
                        null,
                        "service_record",
                        before,
                        result -> service,
                        () -> {
                            if (!version.equals(before.get("service_record_version")))
                                throw new Fault(409, "VERSION_CONFLICT");
                            if (!(start ? "not_started" : "in_progress")
                                    .equals(before.get("service_internal_status")))
                                throw new Fault(409, "STATE_CONFLICT");
                            if (start) {
                                if (parent != null) {
                                    if (!id(text(input, "appointment_version", 20))
                                            .equals(parent.get("version")))
                                        throw new Fault(409, "VERSION_CONFLICT");
                                    if (!Set.of("confirmed", "completed")
                                            .contains(parent.get("appointment_status")))
                                        throw new Fault(409, "STATE_CONFLICT");
                                    // A later accepted revision may have replaced the original pet
                                    // or service.
                                    var accepted =
                                            db.rows(
                                                    """
SELECT 1 FROM appointment_revision_item i JOIN consumption_order_item line
  ON line.store_id=i.store_id AND line.store_pet_id=i.store_pet_id AND line.service_item_id=i.service_item_id
WHERE line.store_id=? AND line.order_item_id=? AND i.appointment_revision_id=(
  SELECT MAX(appointment_revision_id) FROM appointment_revision WHERE store_id=? AND appointment_id=?
  AND revision_status='accepted')
""",
                                                    store,
                                                    before.get("order_item_id"),
                                                    store,
                                                    appt);
                                    if (accepted.isEmpty()) throw new Fault(409, "STATE_CONFLICT");
                                }
                                var checks = input.get("pre_service_check_items");
                                ServiceChecks.before(checks, before.get("service_type").toString());
                                ActiveCare.enteringProgress(db, store, before);
                                if (parent != null
                                        && "confirmed".equals(parent.get("appointment_status"))) {
                                    db.write(
                                            "UPDATE appointment_revision SET"
                                                + " revision_status='superseded' WHERE store_id=?"
                                                + " AND appointment_id=? AND revision_kind='change'"
                                                + " AND revision_status='pending'",
                                            store,
                                            appt);
                                    db.write(
                                            "UPDATE appointment SET"
                                                + " appointment_status='completed',appointment_version=appointment_version+1"
                                                + " WHERE store_id=? AND appointment_id=?",
                                            store,
                                            appt);
                                }
                                db.write(
                                        """
UPDATE service_record SET service_internal_status='in_progress',service_record_version=service_record_version+1,
  service_started_at=UTC_TIMESTAMP(3),service_started_by=?,start_check=? WHERE store_id=? AND service_record_id=?
""",
                                        actor.staff(),
                                        db.encode(checks),
                                        store,
                                        service);
                            } else {
                                var abnormal = input.path("post_service_has_new_abnormality");
                                if (!abnormal.isBoolean()) throw ServiceChecks.required();
                                if (abnormal.asBoolean()
                                        && !input.hasNonNull("new_abnormality_note"))
                                    throw ServiceChecks.required();
                                var note =
                                        input.hasNonNull("new_abnormality_note")
                                                ? text(input, "new_abnormality_note", 500)
                                                : null;
                                var summary =
                                        input.hasNonNull("service_summary")
                                                ? text(input, "service_summary", 2500)
                                                : null;
                                if (!photos.isEmpty()) {
                                    var result = db.one("""
SELECT result_revision FROM service_record WHERE store_id=? AND service_record_id=?
""", store, service);
                                    boolean replace = ((Number) result.get("result_revision")).longValue() > 0;
                                    for (var photo : photos) attach(actor,store, service, photo, replace);
                                }
                                db.write(
                                        """
UPDATE service_record SET service_internal_status='completed',service_record_version=service_record_version+1,
  result_revision=result_revision+1,service_completed_at=UTC_TIMESTAMP(3),service_completed_by=?,
  completion_check=?,service_summary=? WHERE store_id=? AND service_record_id=?
""",
                                        actor.staff(),
                                        db.encode(
                                                map(
                                                        "post_service_has_new_abnormality",
                                                        abnormal.asBoolean(),
                                                        "new_abnormality_note",
                                                        note)),
                                        summary,
                                        store,
                                        service);
                            }
                            return staff(store, service);
                        },
                        result -> {
                            String revision = result.get("service_record_version").toString();
                            var payload =
                                    map(
                                            "service_record_id",
                                            service,
                                            "service_record_version",
                                            revision,
                                            "store_id",
                                            store,
                                            "customer_id",
                                            context.get("customer_id"),
                                            "order_id",
                                            result.get("order_id"),
                                            "message_priority",
                                            start ? "normal" : "important");
                            if (!start)
                                payload.put(
                                        "service_result_version",
                                        db.one(
                                                        "SELECT CAST(result_revision AS CHAR) v"
                                                            + " FROM service_record WHERE"
                                                            + " store_id=? AND service_record_id=?",
                                                        store,
                                                        service)
                                                .get("v"));
                            db.write(
                                    """
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,?,?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""",
                                    store,
                                    action + ":" + service + ":" + revision,
                                    action,
                                    service,
                                    db.encode(payload));
                        });
        // Checks are available to staff on the detail route only.
        return receipt(response);
    }

    static Map<String, Object> receipt(Map<String, Object> response) {
        var receipt = new LinkedHashMap<>(response);
        receipt.keySet()
                .removeAll(
                        List.of(
                                "pre_service_check_items",
                                "post_service_has_new_abnormality",
                                "new_abnormality_note"));
        return receipt;
    }

    void lock(String store, String service) {
        db.one("SELECT service_record_id FROM service_record WHERE store_id=? AND service_record_id=? FOR UPDATE",
                store, service);
    }

    void attach(Actor actor,String store, String service, ServiceChecks.Photo photo, boolean replace) {
        db.one(
                """
SELECT private_media_id FROM private_media WHERE private_media_id=? AND scope_kind='store' AND scope_id=?
  AND media_purpose='service_photo' AND media_state='verified' FOR UPDATE
""",
                photo.asset(),
                store);
        var attached =
                db.rows(
                        """
SELECT private_media_id,resource_kind,resource_id,CAST(resource_slot AS CHAR) slot FROM private_media_attachment WHERE detached_at IS NULL AND
  (private_media_id=? OR (scope_kind='store' AND scope_id=? AND resource_kind='service_record'
    AND resource_id=? AND media_purpose='service_photo' AND resource_slot=?))
""",
                        photo.asset(),
                        store,
                        service,
                        photo.slot());
        for (var row : attached) {
            boolean ownSlot = "service_record".equals(row.get("resource_kind"))
                    && service.equals(row.get("resource_id").toString()) && photo.slot().equals(row.get("slot"));
            if (photo.asset().equals(row.get("private_media_id").toString())) {
                if (ownSlot && attached.size() == 1 && !db.rows("""
SELECT 1 FROM service_media WHERE store_id=? AND service_record_id=? AND comparison_group=? AND media_side=? AND media_ref=?
""", store, service, photo.group(), photo.stage(), photo.asset()).isEmpty()) return;
                throw new Fault(409, "OBJECT_BINDING_CONFLICT");
            }
            if (!replace || !ownSlot || attached.size() != 1) throw new Fault(409, "OBJECT_BINDING_CONFLICT");
        }
        trustedMedia.require(photo.asset(),"store",store,"service_photo",actor.user(),actor.staff());
        if(!attached.isEmpty()){
            db.write("""
UPDATE private_media_attachment SET detached_at=UTC_TIMESTAMP(3)
WHERE private_media_id=? AND scope_kind='store' AND scope_id=? AND resource_kind='service_record'
  AND resource_id=? AND media_purpose='service_photo' AND resource_slot=? AND detached_at IS NULL
""", attached.getFirst().get("private_media_id"), store, service, photo.slot());
        }
        db.write(
                """
INSERT INTO private_media_attachment(private_media_id,scope_kind,scope_id,media_purpose,resource_kind,resource_id,resource_slot,attached_at)
VALUES(?,'store',?,'service_photo','service_record',?,?,UTC_TIMESTAMP(3))
""",
                photo.asset(),
                store,
                service,
                photo.slot());
        if (!attached.isEmpty()) {
            db.write("""
UPDATE service_media SET media_ref=?,recorded_at=UTC_TIMESTAMP(3)
WHERE store_id=? AND service_record_id=? AND comparison_group=? AND media_side=?
""", photo.asset(), store, service, photo.group(), photo.stage());
            return;
        }
        db.write(
                """
INSERT INTO service_media(store_id,service_record_id,comparison_group,media_side,media_ref,recorded_at)
VALUES(?,?,?,?,?,UTC_TIMESTAMP(3))
""",
                store,
                service,
                photo.group(),
                photo.stage(),
                photo.asset());
    }
}
