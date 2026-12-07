package com.newpet.boarding;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.core.*;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class BoardingViews {
    private final Data db;
    private final Pages pages;

    BoardingViews(Data db, Pages pages) {
        this.db = db;
        this.pages = pages;
    }

    private static final String STAY = """
SELECT CAST(b.boarding_id AS CHAR) boarding_id,CAST(b.order_id AS CHAR) order_id,
  CAST(b.order_item_id AS CHAR) order_item_id,CAST(b.customer_id AS CHAR) customer_id,
  CAST(b.store_pet_id AS CHAR) pet_id,CAST(p.owner_pet_id AS CHAR) owner_pet_id,
  b.boarding_status,CAST(b.row_version AS CHAR) row_version,CAST(o.order_amount_version AS CHAR) order_amount_version,
  CAST(i.item_original_unit_price AS CHAR) item_original_unit_price,b.check_in_at,b.expected_checkout_at,
  b.actual_checkout_at,b.boarding_checkout_confirmed_at,b.boarding_billable_nights,
  CAST(bs.settlement_id AS CHAR) settlement_id,s.settlement_status,b.intake_details
FROM boarding_stay b
JOIN consumption_order o ON o.store_id=b.store_id AND o.order_id=b.order_id
JOIN consumption_order_item i ON i.store_id=b.store_id AND i.order_id=b.order_id AND i.order_item_id=b.order_item_id
JOIN store_pet p ON p.store_id=b.store_id AND p.customer_id=b.customer_id AND p.store_pet_id=b.store_pet_id
LEFT JOIN boarding_settlement_item bs ON bs.store_id=b.store_id AND bs.order_id=b.order_id AND bs.boarding_id=b.boarding_id
LEFT JOIN order_settlement s ON s.store_id=bs.store_id AND s.order_id=bs.order_id AND s.settlement_id=bs.settlement_id
WHERE b.store_id=?
""";
    private static final String OWN = """
 AND p.owner_platform_user_id=? AND p.owner_pet_id IS NOT NULL AND EXISTS(
   SELECT 1 FROM store_customer c WHERE c.store_id=b.store_id AND c.customer_id=b.customer_id
     AND c.platform_user_id=p.owner_platform_user_id AND c.binding_state='bound')
""";
    private static final String CARE = """
SELECT CAST(e.boarding_event_id AS CHAR) boarding_event_id,CAST(e.boarding_id AS CHAR) boarding_id,
  CAST(e.row_version AS CHAR) row_version,e.boarding_event_type,e.boarding_event_content,e.occurred_at,
  e.boarding_event_visibility,
  COALESCE((SELECT JSON_ARRAYAGG(CAST(a.private_media_id AS CHAR)) FROM private_media_attachment a
    JOIN private_media m ON m.private_media_id=a.private_media_id AND m.media_state='verified'
    WHERE a.scope_kind='store' AND a.scope_id=e.store_id AND a.resource_kind='boarding_care_event'
      AND a.resource_id=e.boarding_event_id AND a.media_purpose='boarding_care' AND a.detached_at IS NULL),JSON_ARRAY()) media,
  (SELECT new_state FROM audit_log l WHERE l.store_id=e.store_id AND l.object_type='boarding_care_event'
    AND l.object_id=CAST(e.boarding_event_id AS CHAR) AND l.action_key IN ('boarding.care_record','boarding.care_edit')
    ORDER BY l.audit_log_id DESC LIMIT 1) care_state
FROM boarding_care_event e WHERE e.store_id=?
""";

    Map<String, Object> event(String store, String boarding, String event) {
        return care(db.one(CARE + " AND e.boarding_id=? AND e.boarding_event_id=?", store, boarding, event), false);
    }

    public Map<String, Object> detail(String store, String boarding, String user) {
        var row = user == null
                ? db.one(STAY + " AND b.boarding_id=?", store, boarding)
                : db.one(STAY + OWN + " AND b.boarding_id=?", store, user, boarding);
        return project(store, row, user != null);
    }

    public Map<String, Object> list(String store, String user, String view, String cursor, int size) {
        var args = new ArrayList<Object>(List.of(store));
        var where = new StringBuilder();
        String sort = "b.check_in_at";
        boolean ascending = false;
        if (user != null) {
            db.one("SELECT store_id FROM store WHERE store_id=?", store);
            where.append(OWN);
            args.add(user);
        } else {
            String tab = view == null ? "in_store" : view;
            switch (tab) {
                case "in_store" -> {
                    where.append(" AND b.boarding_status='in_store'");
                    sort = "b.expected_checkout_at";
                    ascending = true;
                }
                case "pending_settlement" -> {
                    where.append(" AND b.boarding_status='checked_out' AND s.settlement_status='pending'");
                    sort = "b.boarding_checkout_confirmed_at";
                    ascending = true;
                }
                case "history" -> where.append(" AND b.boarding_status<>'in_store'");
                default -> throw Fault.bad();
            }
        }
        String scope = "boardings:" + Arrays.asList(store, user, view);
        if (cursor != null) {
            var key = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (key.length != 2) throw Fault.bad();
            where.append(" AND (").append(sort).append(",b.boarding_id)")
                    .append(ascending ? ">" : "<").append("(?,CAST(? AS UNSIGNED))");
            args.add(utc(instant(key[0])));
            args.add(id(key[1]));
        }
        args.add(size + 1);
        String column = sort.substring(2), direction = ascending ? " ASC" : " DESC";
        var rows = db.rows(STAY + where + " ORDER BY " + sort + direction + ",b.boarding_id" + direction + " LIMIT ?",
                args.toArray());
        String next = null;
        if (rows.size() > size) {
            rows = rows.subList(0, size);
            var last = rows.getLast();
            next = pages.cursor(last.get(column) + "~" + last.get("boarding_id"), scope);
        }
        return map("items", rows.stream().map(r -> project(store, r, user != null)).toList(), "next_cursor", next);
    }

    private Map<String, Object> project(String store, Map<String, Object> row, boolean customer) {
        String id = row.get("boarding_id").toString();
        var events = db.rows(CARE + " AND e.boarding_id=?"
                        + (customer ? " AND e.boarding_event_visibility='customer_visible'" : "")
                        + " ORDER BY e.occurred_at DESC,e.boarding_event_id DESC", store, id);
        row.put("care_timeline", events.stream().map(event -> care(event, customer)).toList());
        var intake = db.decode(row.remove("intake_details"));
        Object ownerPet = row.remove("owner_pet_id"), status = row.remove("settlement_status");
        if (customer) {
            row.put("pet_id", ownerPet);
            row.put("boarding_status", switch (row.get("boarding_status").toString()) {
                case "in_store" -> "boarding";
                case "cancelled" -> "cancelled";
                default -> "paid".equals(status) || "waived".equals(status) ? "completed" : "pending_settlement";
            });
            row.keySet().removeAll(Set.of("order_item_id", "customer_id", "row_version", "order_amount_version",
                    "item_original_unit_price", "settlement_id", "boarding_checkout_confirmed_at"));
        } else {
            JsonNode belongings = intake.path("boarding_belongings");
            row.put("boarding_belongings", belongings.isArray() ? belongings : List.of());
        }
        return row;
    }

    private Map<String, Object> care(Map<String, Object> row, boolean customer) {
        row.put("boarding_event_media_refs", db.decode(row.remove("media")));
        Object state = row.remove("care_state");
        if (customer) {
            row.keySet().removeAll(Set.of("boarding_id", "row_version", "boarding_event_visibility"));
        } else {
            if (row.get("boarding_event_content") == null) row.remove("boarding_event_content");
            if (state != null) {
                JsonNode details = db.decode(state);
                for (String name : List.of("notify_customer", "boarding_abnormal_handling_status",
                        "boarding_abnormal_handling_result"))
                    if (details.hasNonNull(name)) row.put(name, details.get(name));
            }
        }
        return row;
    }
}
