package com.newpet.boarding;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class BoardingCare {
    private final Data db;
    private final Writes writes;
    private final BoardingViews views;
    private final BoardingMedia media;

    BoardingCare(Data db, Writes writes, BoardingViews views, BoardingMedia media) {
        this.db = db;
        this.writes = writes;
        this.views = views;
        this.media = media;
    }

    public Map<String, Object> save(Actor actor, String stay, String event, JsonNode input, String key, String request) {
        String store = actor.store();
        boolean edit = event != null;
        if (edit)
            fields(input, "row_version", "boarding_event_type", "boarding_event_content", "boarding_event_media_refs",
                    "boarding_event_visibility", "occurred_at", "notify_customer", "boarding_abnormal_handling_status",
                    "boarding_abnormal_handling_result");
        else
            fields(input, "boarding_event_type", "boarding_event_content", "boarding_event_media_refs",
                    "boarding_event_visibility", "occurred_at", "notify_customer", "boarding_abnormal_handling_status");
        var parent = db.one("""
SELECT customer_id,order_id,boarding_status,check_in_at,actual_checkout_at FROM boarding_stay
WHERE store_id=? AND boarding_id=? FOR UPDATE
""", store, stay);
        if (edit) db.one("""
SELECT boarding_event_id FROM boarding_care_event WHERE store_id=? AND boarding_id=? AND boarding_event_id=? FOR UPDATE
""", store, stay, event);
        var before = edit ? views.event(store, stay, event) : null;
        String type = text(input, "boarding_event_type", 16);
        String visibility = text(input, "boarding_event_visibility", 20);
        if (!Set.of("feeding", "walking", "cage_cleaning", "other").contains(type)
                || !Set.of("customer_visible", "store_internal").contains(visibility)) throw Fault.bad();
        Instant happened = instant(text(input, "occurred_at", 64));
        String content = input.has("boarding_event_content") ? text(input, "boarding_event_content", 500) : null;
        var refs = BoardingMedia.ids(input, "boarding_event_media_refs");
        String version = edit ? version(input, "row_version") : null;
        String action = edit ? "boarding.care_edit" : "boarding.care_record";
        return writes.recorded(actor, store, action, edit ? event : stay, key, input, request, null,
                "boarding_care_event", before, result -> result.get("boarding_event_id").toString(),
                edit ? () -> before : null, () -> {
                    if (edit && !version.equals(before.get("row_version"))) throw new Fault(409, "VERSION_CONFLICT");
                    if ("cancelled".equals(parent.get("boarding_status"))) throw new Fault(409, "STATE_CONFLICT");
                    Object departure = parent.get("actual_checkout_at");
                    if (happened.isBefore(instant(parent.get("check_in_at").toString())) || happened.isAfter(db.now())
                            || (departure != null && happened.isAfter(instant(departure.toString())))) throw Fault.bad();
                    String previousStatus = previous(before, "boarding_abnormal_handling_status");
                    String status = input.has("boarding_abnormal_handling_status")
                            ? text(input, "boarding_abnormal_handling_status", 16) : previousStatus;
                    String outcome = input.has("boarding_abnormal_handling_result")
                            ? text(input, "boarding_abnormal_handling_result", 500)
                            : previous(before, "boarding_abnormal_handling_result");
                    if (status != null && (!"other".equals(type) || !Set.of("pending", "handled").contains(status)))
                        throw Fault.bad();
                    if ("handled".equals(status) && (previousStatus == null || outcome == null))
                        throw new Fault(422, "CHECK_REQUIRED");
                    if (outcome != null && !"handled".equals(status)) throw Fault.bad();
                    if ("handled".equals(previousStatus) && !"handled".equals(status))
                        throw new Fault(409, "STATE_CONFLICT");
                    boolean notify = status != null;
                    if (before != null && before.containsKey("notify_customer"))
                        notify = ((JsonNode)before.get("notify_customer")).booleanValue();
                    if (input.has("notify_customer")) {
                        if (!input.path("notify_customer").isBoolean()) throw Fault.bad();
                        notify = input.path("notify_customer").booleanValue();
                    }
                    if (edit && unchanged(before, type, content, refs, visibility, happened, notify, status, outcome))
                        return before;
                    String id = event;
                    if (edit) {
                        db.write("""
UPDATE boarding_care_event SET boarding_event_type=?,boarding_event_content=?,media_refs=?,
  boarding_event_visibility=?,occurred_at=?,row_version=row_version+1
WHERE store_id=? AND boarding_id=? AND boarding_event_id=?
""", type, content, db.encode(refs), visibility, utc(happened), store, stay, event);
                    } else {
                        db.write("""
INSERT INTO boarding_care_event(store_id,boarding_id,boarding_event_type,boarding_event_content,media_refs,
  boarding_event_visibility,occurred_at,recorded_at,boarding_event_created_by_staff_id)
VALUES(?,?,?,?,?,?,?,UTC_TIMESTAMP(3),?)
""", store, stay, type, content, db.encode(refs), visibility, utc(happened), actor.staff());
                        id = db.lastId();
                    }
                    media.replace(store, id, "boarding_care_event", "boarding_care", refs);
                    var result = views.event(store, stay, id);
                    result.put("notify_customer", notify);
                    result.remove("boarding_abnormal_handling_status");
                    result.remove("boarding_abnormal_handling_result");
                    if (status != null) result.put("boarding_abnormal_handling_status", status);
                    if (outcome != null) result.put("boarding_abnormal_handling_result", outcome);
                    if (!edit && notify && "customer_visible".equals(visibility))
                        writes.event(store, "boarding.care", id, "1", map("boarding_id", stay,
                                "customer_id", parent.get("customer_id"), "important", status != null));
                    return result;
                }, ignored -> {});
    }

    private static boolean unchanged(Map<String, Object> row, String type, String content, List<String> refs,
                                     String visibility, Instant happened, boolean notify, String status, String outcome) {
        var oldMedia = new HashSet<String>();
        ((JsonNode)row.get("boarding_event_media_refs")).forEach(v -> oldMedia.add(v.textValue()));
        boolean oldNotify = row.get("notify_customer") instanceof JsonNode n && n.booleanValue();
        return type.equals(row.get("boarding_event_type")) && Objects.equals(content, row.get("boarding_event_content"))
                && oldMedia.equals(new HashSet<>(refs)) && visibility.equals(row.get("boarding_event_visibility"))
                && happened.equals(instant(row.get("occurred_at").toString())) && notify == oldNotify
                && Objects.equals(status, previous(row, "boarding_abnormal_handling_status"))
                && Objects.equals(outcome, previous(row, "boarding_abnormal_handling_result"));
    }

    private static String previous(Map<String, Object> before, String field) {
        return before == null || !before.containsKey(field) ? null : ((JsonNode)before.get(field)).textValue();
    }
}
