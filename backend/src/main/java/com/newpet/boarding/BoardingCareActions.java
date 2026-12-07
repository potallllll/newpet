package com.newpet.boarding;

import static com.newpet.core.Data.*;
import static com.newpet.boarding.BoardingSupport.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class BoardingCareActions {
    private final Data db;
    private final Writes writes;
    private final BoardingViews views;
    private final BoardingSupport support;
    BoardingCareActions(Data db, Writes writes, BoardingViews views, BoardingSupport support) {
        this.db=db; this.writes=writes; this.views=views; this.support=support;
    }

    public Map<String,Object> save(Actor actor, String stay, String event, JsonNode body, String key, String request) {
        boolean edit=event!=null;
        if (edit) fields(body,"row_version","boarding_event_type","boarding_event_content","boarding_event_media_refs",
                "boarding_event_visibility","occurred_at","notify_customer","boarding_abnormal_handling_status",
                "boarding_abnormal_handling_result");
        else fields(body,"boarding_event_type","boarding_event_content","boarding_event_media_refs",
                "boarding_event_visibility","occurred_at","notify_customer","boarding_abnormal_handling_status");
        String store=actor.store(), type=option(body,"boarding_event_type",TYPES),
                vis=option(body,"boarding_event_visibility",VISIBILITY), content=optionalText(body,"boarding_event_content",500);
        String version=edit ? version(body,"row_version") : null;
        Instant occurred=instant(text(body,"occurred_at",64));
        List<String> refs=ids(body,"boarding_event_media_refs");
        var parent=db.one("""
SELECT CAST(customer_id AS CHAR) customer_id,boarding_status,check_in_at,actual_checkout_at FROM boarding_stay
WHERE store_id=? AND boarding_id=? FOR UPDATE
""",store,stay);
        if(edit) db.one("""
SELECT boarding_event_id FROM boarding_care_event WHERE store_id=? AND boarding_id=? AND boarding_event_id=? FOR UPDATE
""",store,stay,event);
        var before=edit ? views.care(store,stay,event) : null;
        return writes.recorded(actor,store, edit ? "boarding.care_edit" : "boarding.care_record",edit ? event : stay,
                key,body,request,null,"boarding_care_event",before,r->r.get("boarding_event_id").toString(),
                edit ? ()->views.care(store,stay,event) : null,
                ()->{
                    if(edit && !version.equals(before.get("row_version"))) throw new Fault(409,"VERSION_CONFLICT");
                    if("cancelled".equals(parent.get("boarding_status"))) throw new Fault(409,"STATE_CONFLICT");
                    if(occurred.isBefore(instant(parent.get("check_in_at").toString())) || occurred.isAfter(db.now()) ||
                            (parent.get("actual_checkout_at")!=null &&
                                    occurred.isAfter(instant(parent.get("actual_checkout_at").toString()))))
                        throw Fault.bad();
                    var previous = CareState.from(before);
                    var state = CareState.requested(body, type, previous);
                    String eventId=event;
                    if(edit) {
                        if(type.equals(before.get("boarding_event_type")) && vis.equals(before.get("boarding_event_visibility"))
                                && Objects.equals(content,before.get("boarding_event_content"))
                                && occurred.equals(instant(before.get("occurred_at").toString()))
                                && refs.equals(before.get("boarding_event_media_refs")) && state.equals(previous)) return before;
                        support.media(store,"boarding_care_event",eventId,"boarding_care",refs);
                        db.write("""
UPDATE boarding_care_event SET boarding_event_type=?,boarding_event_content=?,media_refs=?,boarding_event_visibility=?,
 occurred_at=?,row_version=row_version+1 WHERE store_id=? AND boarding_id=? AND boarding_event_id=?
""",type,content,db.encode(refs),vis,utc(occurred),store,stay,eventId);
                    } else {
                        db.write("""
INSERT INTO boarding_care_event(store_id,boarding_id,boarding_event_type,boarding_event_content,media_refs,
 boarding_event_visibility,occurred_at,recorded_at,boarding_event_created_by_staff_id,boarding_event_performed_by_staff_id)
VALUES(?,?,?,?,?,?,?,UTC_TIMESTAMP(3),?,NULL)
""",store,stay,type,content,db.encode(refs),vis,utc(occurred),actor.staff());
                        eventId=db.lastId();
                        if(!refs.isEmpty()) support.media(store,"boarding_care_event",eventId,"boarding_care",refs);
                    }
                    var result = views.care(store,stay,eventId);
                    state.writeTo(result);
                    return result;
                },r->{
                    if (!edit && "customer_visible".equals(vis) && Boolean.TRUE.equals(r.get("notify_customer"))) {
                        String made=r.get("boarding_event_id").toString();
                        support.event(store,"boarding.care",made,r.get("row_version"),
                                map("boarding_id",stay,"boarding_event_id",made,"customer_id",parent.get("customer_id"),
                                        "important",r.containsKey("boarding_abnormal_handling_status")));
                    }
                });
    }

    private record CareState(boolean notifyCustomer, String status, String result) {
        static CareState from(Map<String,Object> before) {
            if (before == null) return new CareState(false, null, null);
            return new CareState(Boolean.TRUE.equals(before.get("notify_customer")),
                    (String) before.get("boarding_abnormal_handling_status"),
                    (String) before.get("boarding_abnormal_handling_result"));
        }

        static CareState requested(JsonNode body, String type, CareState previous) {
            String status = body.has("boarding_abnormal_handling_status")
                    ? option(body, "boarding_abnormal_handling_status", Set.of("pending","handled")) : previous.status;
            String result = body.has("boarding_abnormal_handling_result")
                    ? text(body, "boarding_abnormal_handling_result", 500) : previous.result;
            if (status != null && !"other".equals(type)) throw Fault.bad();
            if ("handled".equals(status) && (previous.status == null || result == null))
                throw new Fault(422, "CHECK_REQUIRED");
            if ("handled".equals(previous.status) && !"handled".equals(status))
                throw new Fault(409, "STATE_CONFLICT");
            if (result != null && !"handled".equals(status)) throw Fault.bad();
            boolean notify = previous.notifyCustomer || (previous.status == null && status != null);
            if (body.has("notify_customer")) {
                if (!body.path("notify_customer").isBoolean()) throw Fault.bad();
                notify = body.path("notify_customer").booleanValue();
            }
            return new CareState(notify, status, result);
        }

        void writeTo(Map<String,Object> response) {
            response.put("notify_customer", notifyCustomer);
            if (status != null) response.put("boarding_abnormal_handling_status", status);
            if (result != null) response.put("boarding_abnormal_handling_result", result);
        }
    }
}
