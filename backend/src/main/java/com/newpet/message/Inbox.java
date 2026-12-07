package com.newpet.message;

import static com.newpet.core.Data.*;

import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class Inbox {
    private final Data db;
    private final Pages pages;
    private final Writes writes;

    Inbox(Data db, Pages pages, Writes writes) {
        this.db = db;
        this.pages = pages;
        this.writes = writes;
    }

    private static final String VISIBLE = """
FROM in_app_message m JOIN outbox_event e ON e.outbox_event_id=m.outbox_event_id
WHERE m.recipient_user_id=? AND COALESCE(m.visible_payload->>'$.audience','customer')=?
  AND (m.store_id IS NULL OR m.store_id=?)
  AND (e.event_type<>'boarding.care' OR EXISTS(SELECT 1 FROM boarding_care_event c
    WHERE c.store_id=m.store_id AND c.boarding_event_id=CAST(e.subject_id AS UNSIGNED)
      AND c.boarding_event_visibility='customer_visible'))
""";
    private static final String CUSTOMER = """
 AND (m.store_id IS NULL OR EXISTS(SELECT 1 FROM store_customer customer
   WHERE customer.store_id=m.store_id AND customer.platform_user_id=m.recipient_user_id
     AND customer.customer_id=CAST(m.visible_payload->>'$.customer_id' AS UNSIGNED)
     AND customer.binding_state='bound'))
 AND (m.store_id IS NULL OR e.event_type NOT IN ('service.start','service.complete') OR EXISTS(
    SELECT 1 FROM service_record r JOIN store_pet p ON p.store_id=r.store_id AND p.store_pet_id=r.store_pet_id
    WHERE r.store_id=m.store_id AND r.service_record_id=CAST(e.subject_id AS UNSIGNED)
      AND p.owner_platform_user_id=m.recipient_user_id))
 AND (m.store_id IS NULL OR e.event_type NOT IN ('boarding.check_in','boarding.check_out','boarding.care') OR EXISTS(
    SELECT 1 FROM boarding_stay b JOIN store_pet p ON p.store_id=b.store_id AND p.store_pet_id=b.store_pet_id
    WHERE b.store_id=m.store_id AND b.boarding_id=CAST(m.visible_payload->>'$.jump_target.boarding_id' AS UNSIGNED)
      AND p.owner_platform_user_id=m.recipient_user_id))
""";

    private String store(Actor actor, String requested) {
        if (requested != null) id(requested);
        if ("customer".equals(actor.audience())) return requested;
        if (actor.store() == null) throw new Fault(403, "ACTION_FORBIDDEN");
        if (requested != null && !actor.store().equals(requested)) throw Fault.missing();
        return actor.store();
    }

    public Map<String, Object> list(Actor actor, String selected, Boolean unread, String priority, String cursor, int size) {
        if (priority != null && !Set.of("normal", "important").contains(priority)) throw Fault.bad();
        String store = store(actor, selected);
        var args = new ArrayList<Object>(Arrays.asList(actor.user(), actor.audience(), store));
        var query = new StringBuilder(VISIBLE);
        if (actor.audience().equals("customer")) query.append(CUSTOMER);
        if (Boolean.TRUE.equals(unread)) query.append(" AND m.read_at IS NULL");
        if (priority != null) {
            query.append(" AND m.message_priority=?");
            args.add(priority);
        }
        String scope = "messages:" + Arrays.asList(actor.user(), actor.audience(), store, unread, priority);
        if (cursor != null) {
            var key = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (key.length != 2) throw Fault.bad();
            query.append(" AND (m.created_at,m.message_id)<(?,CAST(? AS UNSIGNED))");
            args.add(utc(instant(key[0])));
            args.add(id(key[1]));
        }
        args.add(size + 1);
        var rows = db.rows("""
SELECT CAST(m.message_id AS CHAR) message_id,m.message_type,m.message_priority,
  m.created_at,m.read_at,m.visible_payload
""" + query + " ORDER BY m.created_at DESC,m.message_id DESC LIMIT ?", args.toArray());
        String next = null;
        if (rows.size() > size) {
            rows = rows.subList(0, size);
            var last = rows.getLast();
            next = pages.cursor(last.get("created_at") + "~" + last.get("message_id"), scope);
        }
        for (var row : rows) {
            var payload = db.decode(row.remove("visible_payload"));
            row.put("read_status", row.remove("read_at") != null);
            for (String field : List.of("message_title", "message_summary", "jump_target"))
                row.put(field, payload.path(field).isMissingNode() ? null : payload.get(field));
        }
        return map("items", rows, "next_cursor", next);
    }

    public Map<String, Object> read(Actor actor, String selected, String id, String key, String request) {
        String store = store(actor, selected);
        var row = db.one("SELECT m.read_at,CAST(m.store_id AS CHAR) store_id " + VISIBLE
                        + (actor.audience().equals("customer") ? CUSTOMER : "")
                        + " AND m.message_id=? FOR UPDATE OF m",
                actor.user(), actor.audience(), store, id);
        var receipt = map("acknowledged", true);
        return writes.recorded(actor, (String) row.get("store_id"), "message.read", id, key, Map.of(),
                request, null, "in_app_message", map("acknowledged", row.get("read_at") != null),
                result -> id, () -> receipt, () -> {
                    if (row.get("read_at") == null)
                        db.write("UPDATE in_app_message SET read_at=UTC_TIMESTAMP(3) WHERE message_id=?", id);
                    return receipt;
                }, ignored -> {});
    }
}
