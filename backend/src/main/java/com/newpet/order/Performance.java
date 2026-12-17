package com.newpet.order;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.catalog.BusinessHours;
import com.newpet.core.*;
import org.springframework.stereotype.Component;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.*;

@Component
public class Performance {
    private final Data db;
    private final Pages pages;
    private final OrderViews views;
    private final Writes writes;

    Performance(Data db, Pages pages, OrderViews views, Writes writes) {
        this.db = db;
        this.pages = pages;
        this.views = views;
        this.writes = writes;
    }

    // Store-wide totals include every real posting. A staff share needs the persisted
    // attribution; inventing an owner on read would mask the separately governed legacy backfill.
    private static final String ATTR = "o.order_performance_staff_id";
    private static final String ACTION = "order.change_attribution";

    private record Period(LocalDate from, LocalDate to) {
        private static final LocalDateTime MYSQL_MIN = LocalDate.of(1000,1,1).atStartOfDay();

        private static LocalDate parseDay(String value) {
            if (value == null) return null;
            if (!value.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}")) throw Fault.bad();
            var day = date(value);
            if (day.getYear() == 0) throw Fault.bad();
            return day;
        }

        static Period of(String start, String end) {
            var from = parseDay(start);
            var to = parseDay(end);
            if (from != null && to != null && to.isBefore(from)) throw Fault.bad();
            return new Period(from, to);
        }

        void append(StringBuilder sql, List<Object> args, String column) {
            // Valid full dates may predate MySQL DATETIME. Compare the local midnight
            // in UTC and fold impossible/all-inclusive bounds instead of binding one.
            if (from != null) {
                var lower = utc(from.atStartOfDay(BusinessHours.ZONE).toInstant());
                if (lower.isAfter(MYSQL_MIN)) {
                    sql.append(" AND ").append(column).append(">=?");
                    args.add(lower);
                }
            }
            if (to != null) {
                var upper = utc(to.plusDays(1).atStartOfDay(BusinessHours.ZONE).toInstant());
                if (upper.isAfter(MYSQL_MIN)) {
                    sql.append(" AND ").append(column).append("<?");
                    args.add(upper);
                } else {
                    sql.append(" AND 1=0");
                }
            }
        }
    }

    public Map<String,Object> totals(Actor actor, boolean ownerReport, String staff, String start, String end) {
        if (ownerReport && !"merchant_owner".equals(actor.role())) throw new Fault(403, "ACTION_FORBIDDEN");
        String store = actor.store();
        String who = ownerReport ? staff : actor.staff();
        if (ownerReport && who != null)
            db.one("SELECT staff_id FROM staff WHERE store_id=? AND staff_id=?", store, id(who));
        var period = Period.of(start, end);
        var args = new ArrayList<Object>();
        // A single snapshot, one aggregate per original ledger. No payment-split/refund-allocation fanout.
        var q = new StringBuilder("SELECT ");
        String[] sources = {"payment_record", "refund_record", "wallet_recharge"};
        String[] amounts = {"total_payment_amount", "refund_requested_amount", "recharge_paid_amount"};
        String[] clocks = {"payment_occurred_at", "refunded_at", "occurred_at"};
        String[] aliases = {"consumption_paid", "consumption_refunded", "recharge_paid"};
        for (int i = 0; i < sources.length; i++) {
            if (i > 0) q.append(",");
            q.append("(SELECT COALESCE(SUM(e.").append(amounts[i]).append("),0.00) FROM ")
                    .append(sources[i]).append(" e ");
            if (i < 2 && who != null)
                q.append("JOIN consumption_order o ON o.store_id=e.store_id AND o.order_id=e.order_id ");
            q.append("WHERE e.store_id=?");
            args.add(store);
            if (who != null) {
                q.append(" AND ").append(i == 2 ? "e.staff_id" : ATTR).append("=?");
                args.add(who);
            }
            period.append(q, args, "e." + clocks[i]);
            q.append(") AS ").append(aliases[i]);
        }
        var row = db.one(q.toString(), args.toArray());
        row.put("net_consumption", ((BigDecimal)row.get("consumption_paid"))
                .subtract((BigDecimal)row.get("consumption_refunded")));
        row.replaceAll((k,v) -> ((BigDecimal)v).setScale(2).toPlainString());
        return row;
    }

    static void appendOfflineContact(StringBuilder sql, List<Object> args, String mobile) {
        if (mobile == null) return;
        String national = mobile.startsWith("+86") ? mobile.substring(3) : mobile;
        if (national.matches("1[0-9]{10}")) {
            // Match both store_customer contact formats, never the authenticated account.
            sql.append(" AND c.customer_contact_mobile IN (?,?)");
            args.add(national);
            args.add("+86" + national);
        } else {
            // Preserve exact matching for legacy contacts, including nonstandard +86 text.
            sql.append(" AND c.customer_contact_mobile=?");
            args.add(mobile);
        }
    }

    public Map<String,Object> ownOrders(Actor a, String start, String end, String type,
                                        String customer, String mobile, String cursor, int size) {
        if (type != null && !Set.of("wash_groom","independent_care","boarding","product").contains(type))
            throw Fault.bad();
        if (customer != null) id(customer);
        if (mobile != null && (mobile.isBlank() || mobile.codePointCount(0,mobile.length()) > 24)) throw Fault.bad();
        String scope = "own-performance/" + db.encode(Arrays.asList(a.store(),a.staff(),start,end,type,customer,mobile));
        var args = new ArrayList<Object>(List.of(a.store(),a.staff()));
        var sql = new StringBuilder("""
            WITH selected AS (
              SELECT o.store_id,o.order_id,o.created_at,o.order_type,o.customer_scope_id,c.customer_name
              FROM consumption_order o LEFT JOIN store_customer c ON c.store_id=o.store_id AND c.customer_id=o.customer_id
              WHERE o.store_id=? AND
            """).append(ATTR).append("=?");
        if (type != null) { sql.append(" AND o.order_type=?"); args.add(type); }
        if (customer != null) { sql.append(" AND o.customer_id=?"); args.add(customer); }
        appendOfflineContact(sql, args, mobile);
        Period.of(start,end).append(sql,args,"o.created_at");
        if (cursor != null) {
            var position = pages.verifiedPosition(cursor, scope).split("~",-1);
            if (position.length != 2) throw Fault.bad();
            sql.append(" AND (o.created_at,o.order_id)<(?,CAST(? AS UNSIGNED))");
            args.add(utc(instant(position[0]))); args.add(id(position[1]));
        }
        args.add(size + 1);
        sql.append("""
              ORDER BY o.created_at DESC,o.order_id DESC LIMIT ?
            ) SELECT CAST(o.order_id AS CHAR) order_id,o.created_at,o.customer_name,o.order_type,
              s.final_receivable_amount,p.paid_amount,
              IF(i.order_item_id IS NULL,NULL,COALESCE(i.item_snapshot->>'$.service_item_name',
                i.item_snapshot->>'$.product_name',i.item_snapshot->>'$.item_name',
                IF(i.item_kind='boarding','寄养','项目'))) item_name
            FROM selected o
            LEFT JOIN LATERAL (SELECT CAST(SUM(final_receivable_amount) AS CHAR) final_receivable_amount
                FROM order_settlement WHERE store_id=o.store_id AND order_id=o.order_id) s ON TRUE
            LEFT JOIN LATERAL (SELECT CAST(COALESCE(SUM(total_payment_amount),0.00) AS CHAR) paid_amount
                FROM payment_record WHERE store_id=o.store_id AND order_id=o.order_id
                AND customer_scope_id=o.customer_scope_id) p ON TRUE
            LEFT JOIN consumption_order_item i ON i.store_id=o.store_id AND i.order_id=o.order_id
            ORDER BY o.created_at DESC,o.order_id DESC,i.order_item_id
            """);
        var orders = new LinkedHashMap<String,Map<String,Object>>();
        var names = new HashMap<String,List<Object>>();
        for (var r : db.rows(sql.toString(),args.toArray())) {
            String id = r.get("order_id").toString();
            Object name = r.remove("item_name");
            var items = names.computeIfAbsent(id,k->new ArrayList<>());
            if (name != null) items.add(name);
            r.put("item_names",items);
            orders.putIfAbsent(id,r);
        }
        var rows = new ArrayList<>(orders.values());
        String next = null;
        if (rows.size() > size) {
            rows.removeLast();
            var last = rows.getLast();
            next = pages.cursor(last.get("created_at") + "~" + last.get("order_id"),scope);
        }
        return map("items",rows,"next_cursor",next);
    }

    public Map<String,Object> change(Actor a, String order, JsonNode body, String key, String rid) {
        fields(body,"order_amount_version","order_performance_staff_id","audit_reason");
        String store = a.store(), version = version(body,"order_amount_version"),
                target = version(body,"order_performance_staff_id"), why = reason(body,"audit_reason");
        // Same root lock as the settlement/refund paths; lock before the monetary snapshot.
        db.one("SELECT order_id FROM consumption_order WHERE store_id=? AND order_id=? FOR UPDATE",store,order);
        var before = views.detail(store,order,null);
        return writes.recorded(a,store,ACTION,order,key,
                Writes.CanonicalRequest.withAudit(
                        map("version",version,"target",target,"reason",why), body, "reason")
                        .canonicalOnly(),rid,why,"consumption_order",
                before,r->order,()->before,()-> {
                    boolean owner = "merchant_owner".equals(a.role());
                    Object old = before.get("order_performance_staff_id");
                    // First attribution of a customer request belongs to product confirmation.
                    // Genuine legacy nulls are inventoried separately, never repaired on this route.
                    if (old == null) throw new Fault(409,"STATE_CONFLICT");
                    if (!owner && !a.staff().equals(old)) throw new Fault(403,"ACTION_FORBIDDEN");
                    var worker = db.one("SELECT staff_status FROM staff WHERE store_id=? AND staff_id=? FOR SHARE",store,target);
                    if (!version.equals(before.get("order_amount_version"))) throw new Fault(409,"VERSION_CONFLICT");
                    // Keeping an existing assignment is not a new assignment/restoration.
                    // Even a historical original without a qualifying assign-audit is a
                    // legitimate NOOP; losing that evidence may never warrant new attribution.
                    if (target.equals(old)) return before;
                    String status = (String) worker.get("staff_status");
                    boolean eligible = switch (status) {
                        case "active" -> !db.rows("""
                                SELECT staff_id FROM active_staff_membership WHERE store_id=? AND staff_id=? FOR SHARE
                                """,store,target).isEmpty();
                        case "disabled","removed" -> owner && previouslyAttributed(store,order,target);
                        default -> false;
                    };
                    if (!eligible) throw new Fault(409,"STATE_CONFLICT");
                    db.write("UPDATE consumption_order SET order_performance_staff_id=?,order_amount_version=order_amount_version+1 WHERE store_id=? AND order_id=?",target,store,order);
                    return views.detail(store,order,null);
                },ignored->{});
    }

    // These are the production actions that assign attribution AND audit the consumption
    // order itself. appointment.convert has object_type=appointment, so is not proof.
    // Payment/refund operators and NOOP receipts also explicitly do not qualify. Never
    // search free text, arbitrary nested paths, actor_id, or data from another order.
    private boolean previouslyAttributed(String store, String order, String target) {
        return !db.rows("""
                SELECT 1 FROM audit_log
                WHERE store_id=? AND object_type='consumption_order' AND BINARY object_type='consumption_order'
                  AND object_id=? AND BINARY object_id=?
                  AND actor_type IN ('owner','staff')
                  AND BINARY action_key IN ('service.quick_order','boarding.create',
                                            'product.counter','product.confirm','order.change_attribution')
                  AND ((JSON_TYPE(old_state->'$.order_performance_staff_id') IN ('STRING','INTEGER','UNSIGNED INTEGER')
                        AND BINARY (old_state->>'$.order_performance_staff_id')=?)
                    OR (JSON_TYPE(new_state->'$.order_performance_staff_id') IN ('STRING','INTEGER','UNSIGNED INTEGER')
                        AND BINARY (new_state->>'$.order_performance_staff_id')=?))
                LIMIT 1
                """,store,order,order,target,target).isEmpty();
    }
}
