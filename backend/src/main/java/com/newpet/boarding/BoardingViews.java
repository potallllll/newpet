package com.newpet.boarding;

import static com.newpet.core.Data.*;

import com.newpet.core.*;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class BoardingViews {
    private final Data db;
    private final Pages pages;
    BoardingViews(Data db, Pages pages) { this.db=db; this.pages=pages; }

    private static final String STAFF = """
SELECT CAST(b.boarding_id AS CHAR) boarding_id,CAST(b.order_id AS CHAR) order_id,
 CAST(b.order_item_id AS CHAR) order_item_id,CAST(b.customer_id AS CHAR) customer_id,
 CAST(b.store_pet_id AS CHAR) pet_id,b.boarding_status,CAST(b.row_version AS CHAR) row_version,
 CAST(o.order_amount_version AS CHAR) order_amount_version,CAST(i.item_original_unit_price AS CHAR) item_original_unit_price,
 b.check_in_at,b.expected_checkout_at,b.actual_checkout_at,b.boarding_checkout_confirmed_at,b.boarding_billable_nights,
 CAST(bs.settlement_id AS CHAR) settlement_id,
 COALESCE(JSON_EXTRACT(b.intake_details,'$.boarding_belongings'),JSON_ARRAY()) belongings
FROM boarding_stay b JOIN consumption_order o ON o.store_id=b.store_id AND o.order_id=b.order_id
 JOIN consumption_order_item i ON i.store_id=b.store_id AND i.order_id=b.order_id AND i.order_item_id=b.order_item_id
""";
    private static final String CUSTOMER = """
SELECT CAST(b.boarding_id AS CHAR) boarding_id,CAST(b.order_id AS CHAR) order_id,CAST(p.owner_pet_id AS CHAR) pet_id,
 CASE WHEN b.boarding_status='cancelled' THEN 'cancelled' WHEN b.boarding_status='in_store' THEN 'boarding'
  WHEN s.settlement_status IN ('paid','waived') THEN 'completed' ELSE 'pending_settlement' END boarding_status,
 b.check_in_at,b.expected_checkout_at,b.actual_checkout_at,b.boarding_billable_nights
FROM boarding_stay b JOIN store_customer c ON c.store_id=b.store_id AND c.customer_id=b.customer_id
 JOIN store_pet p ON p.store_id=b.store_id AND p.customer_id=b.customer_id AND p.store_pet_id=b.store_pet_id
  AND p.owner_platform_user_id=c.platform_user_id AND p.owner_pet_id IS NOT NULL
""";
    private static final String BATCH = """
 LEFT JOIN boarding_settlement_item bs ON bs.store_id=b.store_id AND bs.order_id=b.order_id AND bs.boarding_id=b.boarding_id
 LEFT JOIN order_settlement s ON s.store_id=bs.store_id AND s.order_id=bs.order_id AND s.settlement_id=bs.settlement_id
 WHERE b.store_id=?
""";
    private static final String OWN = " AND c.binding_state='bound' AND c.platform_user_id=?";
    private static final String CARE = """
SELECT CAST(e.boarding_event_id AS CHAR) boarding_event_id,CAST(e.boarding_id AS CHAR) boarding_id,
 CAST(e.row_version AS CHAR) row_version,e.boarding_event_type,e.boarding_event_visibility,
 e.boarding_event_content,e.occurred_at,e.media_refs
""";
    private static final String CARE_STATE = """
 , (SELECT l.new_state FROM audit_log l WHERE l.store_id=e.store_id AND l.object_type='boarding_care_event'
    AND l.object_id=CAST(e.boarding_event_id AS CHAR) AND l.action_key IN ('boarding.care_record','boarding.care_edit')
    ORDER BY l.audit_log_id DESC LIMIT 1) care_state
""";
    private static final String CARE_ROWS = " FROM boarding_care_event e WHERE e.store_id=?";

    public Map<String,Object> detail(String store, String id, String user) {
        String sql = (user==null ? STAFF : CUSTOMER) + BATCH + " AND b.boarding_id=?";
        var r = user==null ? db.one(sql, store, id) : db.one(sql + OWN, store, id, user);
        timelines(store, List.of(r), user!=null);
        return r;
    }

    public Map<String,Object> list(String store, String user, String view, String cursor, int size) {
        String scope="boardings/"+store+"/"+(user==null ? "staff" : "customer/"+user)+"/"+view;
        var args=new ArrayList<Object>(); args.add(store);
        String sql=(user==null ? STAFF : CUSTOMER)+BATCH;
        if (user!=null) {
            db.one("SELECT store_id FROM store WHERE store_id=?",store);
            sql+=OWN; args.add(user);
        }
        if (view!=null) sql+=switch(view) {
            case "in_store" -> " AND b.boarding_status='in_store'";
            case "pending_settlement" -> " AND b.boarding_status='checked_out' AND s.settlement_status='pending'";
            case "history" -> " AND (b.boarding_status='cancelled' OR s.settlement_status IN ('paid','waived','cancelled'))";
            default -> throw Fault.bad();
        };
        if(cursor!=null) { sql+=" AND b.boarding_id<CAST(? AS UNSIGNED)"; args.add(pages.after(cursor,scope)); }
        args.add(size+1);
        var rows=db.rows(sql+" ORDER BY b.boarding_id DESC LIMIT ?",args.toArray());
        timelines(store, rows.subList(0,Math.min(size,rows.size())),user!=null);
        return pages.page(rows,"boarding_id",size,scope);
    }

    private void timelines(String store, List<Map<String,Object>> stays, boolean customer) {
        if(stays.isEmpty()) return;
        var found=new HashMap<String,List<Map<String,Object>>>();
        var args=new ArrayList<Object>(); args.add(store);
        for(var stay : stays) {
            String id=stay.get("boarding_id").toString();
            if (!customer) stay.put("boarding_belongings", db.decode(stay.remove("belongings")));
            var events=new ArrayList<Map<String,Object>>(); stay.put("care_timeline",events);
            found.put(id,events); args.add(id);
        }
        String placeholders=String.join(",",Collections.nCopies(stays.size(),"?"));
        var rows=db.rows(CARE + (customer ? "" : CARE_STATE) + CARE_ROWS + " AND e.boarding_id IN ("+placeholders+")"
                +(customer ? " AND e.boarding_event_visibility='customer_visible'" : "")
                +" ORDER BY e.occurred_at DESC,e.boarding_event_id DESC",args.toArray());
        // An ID in event JSON is not an access grant. Recheck live resource attachments
        // when returning customer thumbnails, including after a media revocation.
        Map<String,Set<String>> allowed=new HashMap<>();
        if(customer && rows.stream().anyMatch(r->r.get("media_refs")!=null && !"[]".equals(r.get("media_refs").toString()))) {
            var attachments=db.rows("""
SELECT CAST(e.boarding_event_id AS CHAR) event_id,CAST(m.private_media_id AS CHAR) media_id
FROM boarding_care_event e JOIN private_media_attachment a ON a.scope_kind='store' AND a.scope_id=e.store_id
 AND a.resource_kind='boarding_care_event' AND a.resource_id=e.boarding_event_id
 AND a.media_purpose='boarding_care' AND a.detached_at IS NULL
JOIN private_media m ON m.scope_kind=a.scope_kind AND m.scope_id=a.scope_id AND m.media_purpose=a.media_purpose
 AND m.private_media_id=a.private_media_id AND m.media_state='verified'
WHERE e.store_id=? AND e.boarding_event_visibility='customer_visible' AND e.boarding_id IN (
"""+placeholders+")",args.toArray());
            attachments.forEach(a->allowed.computeIfAbsent(a.get("event_id").toString(),ignored->new HashSet<>())
                    .add(a.get("media_id").toString()));
        }
        for(var r:rows) {
            var list=found.get(r.get("boarding_id").toString());
            if(customer) { r.remove("boarding_id"); r.remove("row_version"); r.remove("boarding_event_visibility"); }
            list.add(shape(r,customer,allowed.getOrDefault(r.get("boarding_event_id").toString(),Set.of())));
        }
    }

    Map<String,Object> care(String store, String stay, String event) {
        return shape(db.one(CARE+CARE_STATE+CARE_ROWS+" AND e.boarding_id=? AND e.boarding_event_id=?",store,stay,event),false,Set.of());
    }

    private Map<String,Object> shape(Map<String,Object> r, boolean customer, Set<String> allowed) {
        Object refs=r.remove("media_refs");
        var media=new ArrayList<String>();
        if(refs!=null) db.decode(refs).forEach(v->{ if(!customer || allowed.contains(v.asText())) media.add(v.asText()); });
        r.put("boarding_event_media_refs",media);
        if (!customer) {
            if (r.get("boarding_event_content")==null) r.remove("boarding_event_content");
            Object snapshot = r.remove("care_state");
            if (snapshot != null) {
                var state = db.decode(snapshot);
                if (state.hasNonNull("notify_customer"))
                    r.put("notify_customer", state.path("notify_customer").booleanValue());
                for (String field : List.of("boarding_abnormal_handling_status", "boarding_abnormal_handling_result"))
                    if (state.hasNonNull(field)) r.put(field, state.path(field).asText());
            }
        }
        return r;
    }
}
