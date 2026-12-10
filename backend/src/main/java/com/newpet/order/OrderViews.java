package com.newpet.order;

import static com.newpet.core.Data.*;

import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import com.newpet.auth.Sessions.Actor;
import com.newpet.catalog.BusinessHours;

import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.util.*;

@Component
public class OrderViews {
    private final Data db;
    private final Pages pages;

    OrderViews(Data db, Pages pages) {
        this.db = db;
        this.pages = pages;
    }

    // Limit the authorized parent set before aggregating. Independent ledger totals avoid
    // multiplying amounts when an order has multiple service rows, payments or refunds.
    private static final String SUMMARY =
            """
SELECT CAST(o.order_id AS CHAR) order_id, CAST(o.store_id AS CHAR) store_id, o.order_type,
  CASE WHEN o.order_status IN ('cancelled','voided','expired') THEN 'cancelled'
       WHEN f.cancelled=f.n AND f.n>0 THEN 'cancelled'
       WHEN f.interrupted > 0 AND f.finished=f.n THEN 'interrupted'
       WHEN o.order_status='completed' THEN 'completed'
       WHEN f.started > 0 OR (f.finished>0 AND f.finished<f.n) OR b.in_store > 0 THEN 'in_progress'
       WHEN (f.finished=f.n AND f.n>0) OR b.departed>0
         OR (o.order_type='product' AND o.order_status='open') THEN 'pending_settlement'
       ELSE 'pending' END customer_visible_status,
  s.original_receivable_amount,s.final_receivable_amount,p.paid_amount,r.refund_amount,
  s.waived,(COALESCE(s.pending,0)+IF(o.order_type='boarding',COALESCE(b.in_store,0),0)) pending,
  o.created_at
FROM selected o
LEFT JOIN LATERAL (SELECT COUNT(*) n, SUM(service_internal_status='interrupted') interrupted,
  SUM(service_internal_status IN ('completed','interrupted','cancelled')) finished,
  SUM(service_internal_status='cancelled') cancelled,
  SUM(service_internal_status='in_progress') started FROM service_record
  WHERE store_id=o.store_id AND order_id=o.order_id) f ON TRUE
LEFT JOIN LATERAL (SELECT SUM(boarding_status='in_store') in_store,SUM(boarding_status='checked_out') departed
  FROM boarding_stay WHERE store_id=o.store_id AND order_id=o.order_id) b ON TRUE
LEFT JOIN LATERAL (SELECT SUM(original_receivable_amount) original_receivable_amount,
  SUM(final_receivable_amount) final_receivable_amount, SUM(settlement_status='waived') waived,
  SUM(settlement_status='pending') pending FROM order_settlement WHERE store_id=o.store_id AND order_id=o.order_id) s ON TRUE
LEFT JOIN LATERAL (SELECT COALESCE(SUM(total_payment_amount),0.00) paid_amount FROM payment_record
  WHERE store_id=o.store_id AND order_id=o.order_id AND customer_scope_id=o.customer_scope_id) p ON TRUE
LEFT JOIN LATERAL (SELECT COALESCE(SUM(refund_requested_amount),0.00) refund_amount FROM refund_record
  WHERE store_id=o.store_id AND order_id=o.order_id) r ON TRUE
ORDER BY o.created_at DESC,o.order_id DESC
""";

    private static final String OWN =
            """
 AND EXISTS (SELECT 1 FROM store_customer c WHERE c.store_id=o.store_id AND c.customer_id=o.customer_id
   AND c.platform_user_id=? AND c.binding_state='bound')
""";

    private static int count(Object value) {
        return value == null ? 0 : ((Number) value).intValue();
    }

    private static void amounts(Map<String, Object> row) {
        BigDecimal paid = (BigDecimal) row.get("paid_amount"),
                refund = (BigDecimal) row.get("refund_amount");
        boolean pending = count(row.remove("pending")) > 0;
        boolean waived = count(row.remove("waived")) > 0;
        String status = "unpaid";
        if (refund.signum() > 0)
            status = refund.compareTo(paid) >= 0 ? "refunded" : "partially_refunded";
        else if (!pending && paid.signum() > 0) status = "paid";
        else if (!pending && waived) status = "waived";
        row.put("payment_status", status);
        row.replaceAll(
                (key, value) -> value instanceof BigDecimal money ? money.toPlainString() : value);
    }

    private List<Map<String, Object>> summaries(String filter, List<Object> args) {
        return summaries(filter, args, false);
    }

    private List<Map<String, Object>> summaries(String filter, List<Object> args, boolean staffRead) {
        String projection = staffRead ? SUMMARY.replaceFirst("o.order_type,", """
o.order_type,CASE WHEN o.order_type='product' AND
""" + ProductScenarios.ALLOWED + " THEN o.business_scenario ELSE NULL END staff_business_scenario,") : SUMMARY;
        var rows =
                db.rows(
                        "WITH selected AS (SELECT"
                            + " o.order_id,o.store_id,o.order_type,o.order_status,o.created_at,o.customer_scope_id"
                            + (staffRead ? ",o.business_scenario,o.customer_id" : "")
                            + " FROM consumption_order o WHERE o.store_id=? "
                                + filter
                                + ") "
                                + projection,
                        args.toArray());
        rows.forEach(OrderViews::amounts);
        return rows;
    }

    // Same authorized OrderListRow as the existing order endpoint, for a bounded history page.
    Map<String,Map<String,Object>> historyOrders(String store,String customer,String user,List<String> ids) {
        if (ids.isEmpty()) return Map.of();
        String marks = String.join(",",Collections.nCopies(ids.size(),"CAST(? AS UNSIGNED)"));
        var args = new ArrayList<Object>(List.of(store,customer,user));
        args.addAll(ids);
        var rows = summaries(" AND o.customer_id=CAST(? AS UNSIGNED)" + OWN + " AND o.order_id IN (" + marks + ")",args);
        var out = new HashMap<String,Map<String,Object>>();
        for(var row : rows) {
            if(out.put((String)row.get("order_id"),row) != null) throw Fault.unavailable();
        }
        return out;
    }

    public Map<String, Object> list(
            String user, String store, String type, String cursor, int size) {
        if (type != null
                && !Set.of("wash_groom", "independent_care", "boarding", "product").contains(type))
            throw Fault.bad();
        db.one("SELECT store_id FROM store WHERE store_id=?", store);
        String scope = "customer-orders/" + user + "/" + store + "/" + type;
        var args = new ArrayList<Object>(List.of(store, user));
        String filter = OWN;
        if (type != null) {
            filter += " AND o.order_type=?";
            args.add(type);
        }
        if (cursor != null) {
            var position = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (position.length != 2) throw Fault.bad();
            filter += " AND (o.created_at,o.order_id)<(?,CAST(? AS UNSIGNED))";
            args.add(utc(instant(position[0])));
            args.add(id(position[1]));
        }
        args.add(size + 1);
        var rows = summaries(filter + " ORDER BY o.created_at DESC,o.order_id DESC LIMIT ?", args);
        String next = null;
        if (rows.size() > size) {
            rows = rows.subList(0, size);
            var last = rows.getLast();
            next = pages.cursor(last.get("created_at") + "~" + last.get("order_id"), scope);
        }
        return map("items", rows, "next_cursor", next);
    }

    public Map<String, Object> detail(String store, String order, String user) {
        boolean staff = user == null;
        var args = new ArrayList<Object>(List.of(store, order));
        if (!staff) args.add(user);
        var header =
                summaries(" AND o.order_id=?" + (staff ? "" : OWN), args).stream()
                        .findFirst()
                        .orElseThrow(Fault::missing);
        return detail(store, order, user, header);
    }

    public Map<String, Object> staffDetail(String store, String order) {
        var row = summaries(" AND o.order_id=?", List.of(store, order), true).stream()
                .findFirst().orElseThrow(Fault::missing);
        return staffRead(store, row);
    }

    private Map<String, Object> staffRead(String store, Map<String, Object> row) {
        // Only the read DTO carries the scenario; never put it into the shared order header.
        var scenario = row.remove("staff_business_scenario");
        var result = detail(store, row.get("order_id").toString(), null, row);
        result.put("business_scenario", scenario);
        return result;
    }

    private Map<String, Object> detail(String store, String order, String user, Map<String, Object> header) {
        boolean staff = user == null;
        // Only owner-pet IDs are meaningful in the customer miniapp.
        String pet = staff ? "i.store_pet_id" : "p.owner_pet_id";
        var items =
                db.rows(
                        """
SELECT CAST(i.order_item_id AS CHAR) order_item_id,CAST(%s AS CHAR) pet_id,
  CAST(i.service_item_id AS CHAR) service_item_id,CAST(i.sku_id AS CHAR) sku_id,
  COALESCE(i.item_snapshot->>'$.service_item_name',i.item_snapshot->>'$.product_name',
    i.item_snapshot->>'$.item_name',IF(i.item_kind='boarding','寄养','项目')) item_name,
  i.requested_quantity,i.confirmed_quantity,CAST(i.item_original_unit_price AS CHAR) item_original_unit_price,
  CAST(i.item_original_amount AS CHAR) item_original_amount
FROM consumption_order_item i LEFT JOIN store_pet p ON p.store_id=i.store_id AND p.customer_id=i.customer_id
  AND p.store_pet_id=i.store_pet_id AND p.owner_platform_user_id=?
WHERE i.store_id=? AND i.order_id=? ORDER BY i.order_item_id
"""
                                .formatted(pet),
                        user,
                        store,
                        order);
        var result =
                map(
                        "order",
                        header,
                        "items",
                        items,
                        "settlements",
                        settlements(store, order, null, staff));
        if (staff) {
            result.putAll(
                    db.one(
                            """
SELECT CAST(customer_id AS CHAR) customer_id,CAST(order_performance_staff_id AS CHAR) order_performance_staff_id,
  CAST(order_amount_version AS CHAR) order_amount_version,order_hold_expires_at
FROM consumption_order WHERE store_id=? AND order_id=?
""",
                            store,
                            order));
            result.put(
                    "service_record_ids",
                    ids(
                            "SELECT service_record_id id FROM service_record WHERE store_id=? AND"
                                + " order_id=? ORDER BY service_record_id",
                            store,
                            order));
            result.put(
                    "boarding_ids",
                    ids(
                            "SELECT boarding_id id FROM boarding_stay WHERE store_id=? AND"
                                + " order_id=? ORDER BY boarding_id",
                            store,
                            order));
        }
        return result;
    }

    public static void dateFilter(StringBuilder filter, List<Object> args, String from, String to) {
        var first = from == null ? null : date(from);
        var last = to == null ? null : date(to);
        if (first != null && last != null && last.isBefore(first)) throw Fault.bad();
        if (first != null) {
            filter.append(" AND o.created_at>=?");
            args.add(utc(first.atStartOfDay(BusinessHours.ZONE).toInstant()));
        }
        if (last != null) {
            filter.append(" AND o.created_at<?");
            args.add(utc(last.plusDays(1).atStartOfDay(BusinessHours.ZONE).toInstant()));
        }
    }

    public static void paymentFilter(StringBuilder filter, List<Object> args, String payment) {
        if (payment == null) return;
        if (!Set.of("unpaid", "paid", "waived", "refunded", "partially_refunded").contains(payment))
            throw Fault.bad();
        filter.append("""
 AND (SELECT CASE
   WHEN r.amount>0 THEN IF(r.amount>=p.amount,'refunded','partially_refunded')
   WHEN NOT s.pending AND p.amount>0 THEN 'paid'
   WHEN NOT s.pending AND s.waived THEN 'waived' ELSE 'unpaid' END
 FROM LATERAL (SELECT COALESCE(SUM(total_payment_amount),0) amount FROM payment_record
      WHERE store_id=o.store_id AND order_id=o.order_id AND customer_scope_id=o.customer_scope_id) p
 JOIN LATERAL (SELECT COALESCE(SUM(refund_requested_amount),0) amount FROM refund_record
      WHERE store_id=o.store_id AND order_id=o.order_id) r ON TRUE
 JOIN LATERAL (SELECT COALESCE(SUM(settlement_status='pending'),0)
      + IF(o.order_type='boarding',(SELECT COUNT(*) FROM boarding_stay b WHERE b.store_id=o.store_id
          AND b.order_id=o.order_id AND b.boarding_status='in_store'),0) pending,
      COALESCE(SUM(settlement_status='waived'),0) waived FROM order_settlement
      WHERE store_id=o.store_id AND order_id=o.order_id) s ON TRUE)=?
""");
        args.add(payment);
    }

    public Map<String, Object> staffList(Actor actor, String type, String customer, String payment,
                                         String from, String to, String attribution, String cursor, int size) {
        if (type != null && !Set.of("wash_groom", "independent_care", "boarding", "product").contains(type))
            throw Fault.bad();
        String store = actor.store();
        String scope = "staff-orders:" + Arrays.asList(store, actor.staff(), actor.role(), type,
                customer, payment, from, to, attribution);
        var args = new ArrayList<Object>(List.of(store));
        var filter = new StringBuilder();
        if (customer != null) {
            db.one("SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=?", store, id(customer));
            filter.append(" AND o.customer_id=?");
            args.add(customer);
        }
        if (attribution != null) {
            if (!"merchant_owner".equals(actor.role())) throw new Fault(403, "ACTION_FORBIDDEN");
            db.one("SELECT staff_id FROM staff WHERE store_id=? AND staff_id=?", store, id(attribution));
            // Product requests awaiting confirmation can have no owner; do not synthesize
            // an assignment here or in performance reads before an audited legacy repair.
            filter.append(" AND o.order_performance_staff_id=?");
            args.add(attribution);
        }
        if (type != null) {
            filter.append(" AND o.order_type=?");
            args.add(type);
        }
        dateFilter(filter, args, from, to);
        paymentFilter(filter, args, payment);
        if (cursor != null) {
            var position = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (position.length != 2) throw Fault.bad();
            filter.append(" AND (o.created_at,o.order_id)<(?,CAST(? AS UNSIGNED))");
            args.add(utc(instant(position[0])));
            args.add(id(position[1]));
        }
        args.add(size + 1);
        var rows = summaries(filter + " ORDER BY o.created_at DESC,o.order_id DESC LIMIT ?", args, true);
        String next = null;
        if (rows.size() > size) {
            rows = rows.subList(0, size);
            var last = rows.getLast();
            next = pages.cursor(last.get("created_at") + "~" + last.get("order_id"), scope);
        }
        return map("items", rows.stream().map(row -> staffRead(store, row)).toList(),
                "next_cursor", next);
    }

    public Map<String, Object> staffHolds(Actor actor, String holdState, String type, String cursor, int size) {
        if (holdState != null && !Set.of("open", "released").contains(holdState)) throw Fault.bad();
        if (type != null && !Set.of("wash_groom", "independent_care", "boarding").contains(type))
            throw Fault.bad();
        String store = actor.store(), state = holdState == null ? "open" : holdState;
        String scope = "staff-holds:" + Arrays.asList(store, actor.staff(), actor.role(), state, type);
        var args = new ArrayList<Object>(List.of(store, state.equals("open")));
        var filter = new StringBuilder("""
SELECT CAST(s.settlement_id AS CHAR) settlement_id,CAST(s.order_id AS CHAR) order_id,s.order_held_at
FROM order_settlement s JOIN consumption_order o ON o.store_id=s.store_id AND o.order_id=s.order_id
WHERE s.store_id=? AND s.is_on_hold=? AND s.order_held_at IS NOT NULL
  AND o.order_type IN ('wash_groom','independent_care','boarding')
""");
        if (type != null) {
            filter.append(" AND o.order_type=?");
            args.add(type);
        }
        if (cursor != null) {
            var position = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (position.length != 2) throw Fault.bad();
            filter.append(" AND (s.order_held_at,s.settlement_id)>(?,CAST(? AS UNSIGNED))");
            args.add(utc(instant(position[0])));
            args.add(id(position[1]));
        }
        args.add(size + 1);
        var rows = db.rows(filter + " ORDER BY s.order_held_at,s.settlement_id LIMIT ?", args.toArray());
        String next = null;
        if (rows.size() > size) {
            rows = rows.subList(0, size);
            var last = rows.getLast();
            next = pages.cursor(last.get("order_held_at") + "~" + last.get("settlement_id"), scope);
        }
        return map("items", rows.stream()
                .map(row -> staffSettlement(store, row.get("order_id").toString(), row.get("settlement_id").toString()))
                .toList(), "next_cursor", next);
    }

    private List<String> ids(String query, Object... args) {
        return db.rows(query, args).stream().map(row -> row.get("id").toString()).toList();
    }

    public Map<String, Object> staffSettlement(String store, String order, String settlement) {
        return settlements(store, order, settlement, true).stream()
                .findFirst()
                .orElseThrow(Fault::missing);
    }

    private List<Map<String, Object>> settlements(
            String store, String order, String target, boolean staff) {
        String staffFields =
                staff
                        ? """
,CAST(o.order_amount_version AS CHAR) order_amount_version,s.settlement_status,s.settlement_scope,
s.is_on_hold order_on_hold,s.order_held_at,s.order_hold_released_at,
COALESCE((SELECT CAST(cr.coupon_instance_id AS CHAR) FROM coupon_redemption cr WHERE cr.store_id=s.store_id
  AND cr.settlement_id=s.settlement_id AND cr.entitlement_kind='coupon'),
 (SELECT CAST(cl.coupon_instance_id AS CHAR) FROM coupon_settlement_lock cl
  WHERE s.settlement_status='pending' AND cl.ordinary_order_guard=s.order_id AND cl.store_id=s.store_id
   AND cl.settlement_id=s.settlement_id AND cl.lock_expires_at>UTC_TIMESTAMP(3)
   AND EXISTS (SELECT 1 FROM audit_log a WHERE a.store_id=cl.store_id AND a.object_type='order_settlement'
     AND a.object_id=CAST(cl.settlement_id AS CHAR) AND a.action_key='settlement.coupon_lock'
     AND a.new_state->>'$.nonce'=HEX(cl.lock_token)))) coupon_instance_id
"""
                        : "";
        var args = new ArrayList<Object>(List.of(store, order));
        if (target != null) args.add(target);
        var rows =
                db.rows(
                        """
SELECT CAST(s.settlement_id AS CHAR) settlement_id,CAST(s.order_id AS CHAR) order_id,
  s.original_receivable_amount,s.final_receivable_amount,s.manual_adjustment_amount,s.settled_at,
  (s.settlement_status='waived')+0 waived,(s.settlement_status='pending')+0 pending,
  (SELECT COALESCE(SUM(total_payment_amount),0.00) FROM payment_record WHERE store_id=s.store_id
   AND settlement_id=s.settlement_id AND customer_scope_id=o.customer_scope_id) paid_amount,
  (SELECT COALESCE(SUM(refund_requested_amount),0.00) FROM refund_record WHERE store_id=s.store_id
   AND settlement_id=s.settlement_id) refund_amount
"""
                                + staffFields
                                + """
 FROM order_settlement s JOIN consumption_order o ON o.store_id=s.store_id AND o.order_id=s.order_id
 WHERE s.store_id=? AND s.order_id=?
"""
                                + (target != null ? " AND s.settlement_id=?" : "")
                                + " ORDER BY s.settlement_id",
                        args.toArray());
        for (var row : rows) {
            amounts(row);
            if (staff) {
                row.put(
                        "order_on_hold",
                        Boolean.TRUE.equals(row.get("order_on_hold"))
                                || "1".equals(String.valueOf(row.get("order_on_hold"))));
                row.put(
                        "boarding_ids",
                        "boarding_batch".equals(row.get("settlement_scope"))
                                ? ids(
                                        "SELECT boarding_id id FROM boarding_settlement_item WHERE"
                                            + " store_id=? AND settlement_id=? ORDER BY"
                                            + " boarding_id",
                                        store,
                                        row.get("settlement_id"))
                                : List.of());
            }
        }
        return rows;
    }
}
