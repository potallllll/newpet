package com.newpet.catalog;

import static com.newpet.core.Data.*;

import com.newpet.core.Data;

import org.springframework.stereotype.Component;

import java.time.*;
import java.util.*;

@Component
public class Workbench {
    private final Data db;
    private static final ZoneId BUSINESS_ZONE = ZoneId.of("Asia/Shanghai");

    Workbench(Data db) {
        this.db = db;
    }

    public Map<String, Object> read(String store) {
        Instant now = db.now();
        LocalDate day = now.atZone(BUSINESS_ZONE).toLocalDate();
        String today = day.toString();
        var appointments =
                db.rows(
                        """
SELECT CAST(a.appointment_id AS CHAR) resource_id,NULL order_id,
       COALESCE(p.proposed_start_at,a.requested_start_at) occurred_at
FROM appointment a LEFT JOIN appointment_revision p ON p.store_id=a.store_id AND p.appointment_id=a.appointment_id
  AND p.revision_kind='change' AND p.revision_status='pending' AND p.change_deadline_at>UTC_TIMESTAMP(3)
WHERE a.store_id=? AND ((a.appointment_status='pending' AND a.requested_start_at>UTC_TIMESTAMP(3)
  AND p.appointment_revision_id IS NULL) OR (a.appointment_status IN ('pending','confirmed') AND p.initiated_by_type='customer'))
ORDER BY occurred_at,a.created_at,a.appointment_id LIMIT 50
""",
                        store);
        var products =
                db.rows(
                        """
SELECT CAST(order_id AS CHAR) resource_id,CAST(order_id AS CHAR) order_id,created_at occurred_at
FROM consumption_order WHERE store_id=? AND order_type='product' AND order_status='requested'
ORDER BY created_at,order_id LIMIT 50
""",
                        store);
        var services =
                db.rows(
                        """
SELECT CAST(r.service_record_id AS CHAR) resource_id,CAST(o.order_id AS CHAR) order_id,
       COALESCE(r.service_started_at,o.created_at) occurred_at FROM service_record r
JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
WHERE r.store_id=? AND o.order_status='open' AND r.service_internal_status IN ('not_started','in_progress')
ORDER BY occurred_at,r.service_record_id LIMIT 50
""",
                        store);
        var boarding =
                db.rows(
                        """
SELECT CAST(boarding_id AS CHAR) resource_id,CAST(order_id AS CHAR) order_id,check_in_at occurred_at
FROM boarding_stay WHERE store_id=? AND boarding_status='in_store' ORDER BY check_in_at,boarding_id LIMIT 50
""",
                        store);
        var due =
                db.rows(
                        """
SELECT CAST(s.settlement_id AS CHAR) resource_id,CAST(s.order_id AS CHAR) order_id,
  COALESCE(s.order_held_at,s.created_at) occurred_at
FROM order_settlement s JOIN consumption_order o ON o.store_id=s.store_id AND o.order_id=s.order_id
WHERE s.store_id=? AND s.settlement_status='pending' AND o.order_status='open'
  AND ((o.order_type='boarding' AND s.settlement_scope='boarding_batch'
    AND EXISTS(SELECT 1 FROM boarding_settlement_item i WHERE i.store_id=s.store_id
      AND i.order_id=s.order_id AND i.settlement_id=s.settlement_id)
    AND (NOT s.is_on_hold OR s.order_held_at>=?))
  OR (EXISTS(SELECT 1 FROM service_record r WHERE r.store_id=s.store_id
    AND r.order_id=s.order_id AND r.service_internal_status IN ('completed','interrupted'))
    AND NOT EXISTS(SELECT 1 FROM service_record r WHERE r.store_id=s.store_id AND r.order_id=s.order_id
       AND r.service_internal_status IN ('not_started','in_progress'))))
ORDER BY occurred_at,s.settlement_id LIMIT 50
""",
                        store, utc(day.atStartOfDay(BUSINESS_ZONE).toInstant()));
        var exceptions = entries(due, "settlement");
        var boardingDue = db.rows("""
SELECT CAST(b.boarding_id AS CHAR) resource_id,CAST(b.order_id AS CHAR) order_id,b.expected_checkout_at occurred_at
FROM boarding_stay b WHERE b.store_id=? AND b.boarding_status<>'cancelled' AND (
 (b.boarding_status='in_store' AND b.expected_checkout_at<?)
 OR EXISTS(SELECT 1 FROM boarding_care_event e WHERE e.store_id=b.store_id AND e.boarding_id=b.boarding_id
   AND (SELECT l.new_state->>'$.boarding_abnormal_handling_status' FROM audit_log l
     WHERE l.store_id=e.store_id AND l.object_type='boarding_care_event'
       AND l.object_id=CAST(e.boarding_event_id AS CHAR) AND l.action_key IN ('boarding.care_record','boarding.care_edit')
     ORDER BY l.audit_log_id DESC LIMIT 1)='pending'))
ORDER BY occurred_at,b.boarding_id LIMIT 50
""", store, utc(day.plusDays(1).atStartOfDay(BUSINESS_ZONE).toInstant()));
        exceptions.addAll(entries(boardingDue, "boarding"));
        var schedule =
                db.one(
                        "SELECT store_business_hours,store_temporary_closures FROM store WHERE"
                            + " store_id=?",
                        store);
        var hours = db.decode(schedule.get("store_business_hours"));
        var closures = db.decode(schedule.get("store_temporary_closures"));
        var closureAffected =
                db
                        .rows(
                                """
SELECT CAST(a.appointment_id AS CHAR) resource_id,CAST(o.order_id AS CHAR) order_id,
    a.confirmed_start_at occurred_at
FROM appointment a LEFT JOIN consumption_order o ON o.store_id=a.store_id AND o.appointment_id=a.appointment_id
WHERE a.store_id=? AND a.appointment_status='confirmed'
  AND (o.order_id IS NULL OR (o.order_status='open' AND EXISTS(
    SELECT 1 FROM service_record r WHERE r.store_id=o.store_id AND r.order_id=o.order_id
      AND r.service_internal_status='not_started')))
ORDER BY occurred_at,a.appointment_id
""",
                                store)
                        .stream()
                        .filter(
                                row -> {
                                    Instant start =
                                            Instant.parse(row.get("occurred_at").toString());
                                    return (row.get("order_id") == null && !start.isAfter(now))
                                            || !BusinessHours.isOpen(hours, closures, start);
                                })
                        .limit(50)
                        .toList();
        exceptions.addAll(entries(closureAffected, "appointment"));
        exceptions.sort(Comparator.comparing(row -> row.get("occurred_at").toString()));
        return map(
                "business_date",
                today,
                "pending_appointment",
                entries(appointments, "appointment"),
                "pending_product",
                entries(products, "product_order"),
                "active_service",
                entries(services, "service"),
                "active_boarding",
                entries(boarding, "boarding"),
                "exception_and_due",
                exceptions.stream().limit(50).toList());
    }

    private List<Map<String, Object>> entries(List<Map<String, Object>> rows, String kind) {
        for (var row : rows) {
            row.put("kind", kind);
            row.put(
                    "business_date",
                    Instant.parse(row.get("occurred_at").toString())
                            .atZone(BUSINESS_ZONE)
                            .toLocalDate()
                            .toString());
        }
        return rows;
    }
}
