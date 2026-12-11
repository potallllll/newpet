package com.newpet.message;

import static com.newpet.core.Data.*;

import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import com.newpet.core.Writes;

import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class Messages {
    private final Data db;
    private final Pages pages;
    private final Writes writes;
    private final NoticeCatalog catalog;

    private static final String OWN = """
             FROM in_app_message m JOIN outbox_event e ON e.outbox_event_id=m.outbox_event_id
               AND e.store_id=m.store_id
             WHERE m.recipient_user_id=? AND m.store_id=?
             """;
    private static final String STAFF_VISIBLE = """
             m.message_type='staff.appointment.create' AND e.event_type='appointment.create'
             AND EXISTS(SELECT 1 FROM appointment a WHERE a.store_id=e.store_id
               AND a.appointment_id=CAST(e.subject_id AS UNSIGNED)
               AND CAST(a.appointment_id AS CHAR)=e.subject_id)
             """;

    private String visibility(Actor actor, boolean lock) {
        return "staff".equals(actor.audience()) ? STAFF_VISIBLE
                : "m.message_type=e.event_type AND " + catalog.visibility(lock);
    }
    private static final Map<String, Object> ACK = Collections.singletonMap("acknowledged", true);

    Messages(Data db, Pages pages, Writes writes, NoticeCatalog catalog) {
        this.catalog=catalog;
        this.db = db;
        this.pages = pages;
        this.writes = writes;
    }

    // A customer store is an explicit client selection, not the actor's possible staff membership
    // and not a guess based on its number of bindings. A selector never confers authorization.
    private String context(Actor actor, String selectedStore) {
        if (selectedStore != null) id(selectedStore);
        if ("staff".equals(actor.audience())) {
            if (selectedStore != null && !selectedStore.equals(actor.store())) throw Fault.missing();
            return actor.store();
        }
        return selectedStore;
    }

    public Map<String, Object> list(Actor actor, String selectedStore, boolean unread, String priority, String cursor, int size) {
        if (priority != null && !Set.of("normal", "important").contains(priority)) throw Fault.bad();
        String store = context(actor, selectedStore);
        String scope = "messages/" + actor.audience() + "/" + actor.user() + "/" + store + "/" + unread + "/" + priority;
        var args = new ArrayList<Object>();
        var where = new StringBuilder();
        if (cursor != null) {
            String[] position = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (position.length != 2) throw Fault.bad();
            where.append(" AND (m.created_at,m.message_id)<(?,CAST(? AS UNSIGNED))");
            args.add(utc(instant(position[0])));
            args.add(id(position[1]));
        }
        if (store == null) return map("items", List.of(), "next_cursor", null);
        if (unread) where.append(" AND m.read_at IS NULL");
        if (priority != null) {
            where.append(" AND m.message_priority=?");
            args.add(priority);
        }
        args.addFirst(store);
        args.addFirst(actor.user());
        args.add(size + 1);
        var rows = db.rows("""
                SELECT CAST(m.message_id AS CHAR) message_id,m.message_type,m.message_priority,m.created_at,m.read_at,
                       CASE WHEN e.event_type='boarding.care' THEN
                         (SELECT CAST(x.boarding_id AS CHAR) FROM boarding_care_event x WHERE x.store_id=m.store_id
                           AND x.boarding_event_id=CAST(e.subject_id AS UNSIGNED))
                         ELSE e.subject_id END target_id,
                """ + NoticeCatalog.rechargeValue(NoticeCatalog.RECHARGE_CREDIT) + " credited,"
                    + NoticeCatalog.rechargeValue(NoticeCatalog.RECHARGE_AFTER) + " balance_after,"
                    + NoticeCatalog.rechargeValue(NoticeCatalog.RECHARGE_GIFTS) + " original_gift_count "
                    + OWN + " AND " + visibility(actor,false) + where
                        + " ORDER BY m.created_at DESC,m.message_id DESC LIMIT ?", args.toArray());
        String next = null;
        if (rows.size() > size) {
            rows = rows.subList(0, size);
            var last = rows.getLast();
            next = pages.cursor(last.get("created_at") + "~" + last.get("message_id"), scope);
        }
        for (var row : rows) {
            var notice = NoticeCatalog.STAFF_APPOINTMENT_TYPE.equals(row.get("message_type"))
                    ? NoticeCatalog.STAFF_APPOINTMENT : catalog.notice(row.get("message_type").toString());
            // The canonical target and fixed templates cannot expose a stale or hand-edited JSON link.
            row.put("message_title", notice.title());
            row.put("message_summary", notice.summary(row.remove("credited"), row.remove("balance_after"),
                    row.remove("original_gift_count")));
            row.put("jump_target", notice.source().target(store, row.remove("target_id")));
            row.put("read_status", row.remove("read_at") != null);
        }
        return map("items", rows, "next_cursor", next);
    }

    public Map<String, Object> read(Actor actor, String selectedStore, String message, String key, String requestId) {
        id(message);
        String store = context(actor, selectedStore);
        if (store == null) throw Fault.missing();
        // Lock the message for update on its initial authoritative read. The nested select holds
        // the business/binding visibility facts stable. Re-check even when replaying a completed receipt.
        var current = db.one("SELECT m.read_at " + OWN + " AND m.message_id=? AND "
                        + visibility(actor,true) + " FOR UPDATE OF m",
                actor.user(), store, message);
        boolean alreadyRead = current.get("read_at") != null;
        return writes.recorded(actor, store, "message.read", message, key, Map.of(), requestId, null,
                "in_app_message", map("acknowledged", alreadyRead), ignored -> message, () -> ACK, () -> {
                    if (!alreadyRead) db.write("UPDATE in_app_message SET read_at=UTC_TIMESTAMP(3)"
                            + " WHERE message_id=? AND read_at IS NULL", message);
                    return ACK;
                }, ignored -> {});
    }
}
