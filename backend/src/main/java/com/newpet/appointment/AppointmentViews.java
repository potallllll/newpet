package com.newpet.appointment;

import static com.newpet.core.Data.*;

import com.newpet.auth.Sessions;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Pages;

import org.springframework.stereotype.Component;

import java.time.*;
import java.util.*;

@Component
public class AppointmentViews {
    private final Data db;
    private final Pages pages;
    private final AppointmentExpiry expiry;

    AppointmentViews(Data db, Pages pages, AppointmentExpiry expiry) {
        this.db = db;
        this.pages = pages;
        this.expiry = expiry;
    }

    private List<Map<String, Object>> items(
            Object store, Object customer, Object revision, String projection) {
        boolean staff = projection.startsWith("staff");
        String extra = staff ? ",p.pet_name" : "";
        if (projection.equals("staffDetail")) extra += ",p.species pet_type,p.breed pet_breed";
        var lines =
                db.rows(
                        """
SELECT CAST(p.owner_pet_id AS CHAR) pet_id,CAST(i.service_item_id AS CHAR) service_item_id
"""
                                + extra
                                + """
 FROM appointment_revision_item i JOIN store_pet p ON p.store_pet_id=i.store_pet_id
  AND p.customer_id=i.customer_id AND p.store_id=i.store_id
WHERE i.store_id=? AND i.customer_id=? AND i.appointment_revision_id=? ORDER BY i.line_no
""",
                        store,
                        customer,
                        revision);
        for (var line : lines)
            if (line.get("service_item_id") == null) line.remove("service_item_id");
        return lines;
    }

    public Map<String, Object> detail(String store, String id, String user, String projection) {
        String sql =
                """
SELECT CAST(a.appointment_id AS CHAR) appointment_id,CAST(a.store_id AS CHAR) store_id,
  CAST(a.customer_id AS CHAR) customer_id,a.appointment_type,a.appointment_status,
  CAST(a.appointment_version AS CHAR) appointment_version,a.requested_start_at,a.confirmed_start_at,
  a.expected_checkout_at boarding_checkout_at,a.special_request,c.customer_name,c.customer_contact_mobile,
  c.customer_contact_wechat FROM appointment a JOIN store_customer c ON c.store_id=a.store_id
  AND c.customer_id=a.customer_id WHERE a.store_id=? AND a.appointment_id=?
""";
        var row =
                user == null
                        ? db.one(sql, store, id)
                        : db.one(
                                sql + " AND c.platform_user_id=? AND c.binding_state='bound'",
                                store,
                                id,
                                user);
        var customer = row.get("customer_id");
        var revision =
                db.one(
                        """
SELECT appointment_revision_id id FROM appointment_revision WHERE store_id=? AND customer_id=? AND appointment_id=?
  AND (revision_kind='initial' OR revision_status='accepted')
ORDER BY appointment_revision_id DESC LIMIT 1
""",
                        store,
                        customer,
                        id);
        var revisionId = revision.get("id");
        if (!"boarding".equals(row.get("appointment_type"))) {
            var type =
                    db.one(
                                    """
SELECT COALESCE(service_item_snapshot->>'$.appointment_type',service_item_snapshot->>'$.business_item_category') category
FROM appointment_revision_item WHERE store_id=? AND customer_id=? AND appointment_revision_id=? ORDER BY line_no LIMIT 1
""",
                                    store,
                                    customer,
                                    revisionId)
                            .get("category");
            if (!"wash".equals(type) && !"groom".equals(type))
                throw new Fault(409, "STATE_CONFLICT");
            row.put("appointment_type", type);
        }
        row.put("items", items(store, customer, revisionId, projection));
        row.put("active_proposal", null);
        row.put("store_response_reason", null);
        row.put("appointment_cancel_reason", null);
        String status = row.get("appointment_status").toString();
        if ("pending".equals(status)
                && !Instant.parse(row.get("requested_start_at").toString()).isAfter(db.now())) {
            expiry.close(store, id, UUID.randomUUID().toString());
            var current =
                    db.one(
                            "SELECT appointment_status,CAST(appointment_version AS CHAR)"
                                + " appointment_version,confirmed_start_at FROM appointment WHERE"
                                + " store_id=? AND appointment_id=? FOR SHARE",
                            store,
                            id);
            row.putAll(current);
        } else if (Set.of("pending", "confirmed").contains(status)) {
            var proposals =
                    db.rows(
                            """
SELECT CAST(appointment_revision_id AS CHAR) reschedule_proposal_id,initiated_by_type reschedule_proposed_by_actor_type,
    change_deadline_at reschedule_proposal_expires_at,proposed_start_at requested_start_at,proposed_checkout_at boarding_checkout_at
FROM appointment_revision WHERE store_id=? AND customer_id=? AND appointment_id=? AND revision_kind='change'
  AND revision_status='pending' AND change_deadline_at>UTC_TIMESTAMP(3)
""",
                            store,
                            customer,
                            id);
            if (!proposals.isEmpty()) {
                var proposal = proposals.getFirst();
                proposal.put(
                        "items",
                        items(store, customer, proposal.get("reschedule_proposal_id"), "summary"));
                proposal.put("store_response_reason", null);
                row.put("active_proposal", proposal);
                row.put(
                        "appointment_status",
                        "staff".equals(proposal.get("reschedule_proposed_by_actor_type"))
                                ? "awaiting_customer"
                                : "awaiting_store");
            }
        } else if ("cancelled".equals(status)
                && !db.rows(
                                """
SELECT 1 FROM audit_log WHERE store_id=? AND object_type='appointment' AND object_id=?
AND action_key='appointment.mark_no_show' LIMIT 1
""",
                                store,
                                id)
                        .isEmpty()) row.put("appointment_cancel_reason", "no_show");
        if (!projection.equals("staffDetail")) {
            row.remove("customer_id");
            row.remove("customer_contact_mobile");
            row.remove("customer_contact_wechat");
        }
        if (!projection.startsWith("staff")) row.remove("customer_name");
        if (!Set.of("staffDetail", "customerDetail").contains(projection))
            row.remove("special_request");
        return row;
    }

    public Map<String, Object> list(
            Sessions.Actor actor, String view, String day, String type, String cursor, int limit) {
        if (!Set.of("pending", "confirmed", "history", "day_slots").contains(view))
            throw Fault.bad();
        if (type != null && !Set.of("wash", "groom", "boarding").contains(type)) throw Fault.bad();
        LocalDate date = day == null ? null : date(day);
        if (view.equals("day_slots") && date == null)
            date = db.now().atZone(Appointments.SHANGHAI).toLocalDate();
        String scope =
                "appointments:"
                        + actor.user()
                        + ":"
                        + actor.store()
                        + ":"
                        + view
                        + ":"
                        + date
                        + ":"
                        + type;
        String filter =
                switch (view) {
                    case "pending" ->
                            "(a.appointment_status='pending' AND"
                                    + " a.requested_start_at>UTC_TIMESTAMP(3) AND"
                                    + " COALESCE(p.initiated_by_type,'customer')='customer' OR"
                                    + " a.appointment_status='confirmed' AND"
                                    + " p.initiated_by_type='customer')";
                    case "confirmed", "day_slots" -> "a.appointment_status='confirmed'";
                    default ->
                            "(a.appointment_status IN"
                                    + " ('cancelled','rejected','completed','expired') OR"
                                    + " a.appointment_status='pending' AND"
                                    + " a.requested_start_at<=UTC_TIMESTAMP(3))";
                };
        String sort =
                view.equals("pending")
                        ? "COALESCE(p.proposed_start_at,a.requested_start_at)"
                        : "COALESCE(a.confirmed_start_at,a.requested_start_at)";
        var args = new ArrayList<Object>();
        args.add(actor.store());
        if (type != null) {
            if (type.equals("boarding")) filter += " AND a.appointment_type='boarding'";
            else {
                filter +=
                        """
 AND ?=(SELECT COALESCE(i.service_item_snapshot->>'$.appointment_type',i.service_item_snapshot->>'$.business_item_category')
   FROM appointment_revision r JOIN appointment_revision_item i ON i.appointment_revision_id=r.appointment_revision_id
   WHERE r.appointment_id=a.appointment_id AND (r.revision_kind='initial' OR r.revision_status='accepted')
   ORDER BY r.appointment_revision_id DESC,i.line_no LIMIT 1)
""";
                args.add(type);
            }
        }
        if (date != null) {
            filter += " AND " + sort + ">=? AND " + sort + "<?";
            args.add(utc(date.atStartOfDay(Appointments.SHANGHAI).toInstant()));
            args.add(utc(date.plusDays(1).atStartOfDay(Appointments.SHANGHAI).toInstant()));
        }
        boolean history = view.equals("history");
        String seek = "";
        if (cursor != null) {
            String[] key = pages.verifiedPosition(cursor, scope).split("~", -1);
            if (key.length != 3) throw Fault.bad();
            LocalDateTime sortTime = utc(instant(key[0]));
            seek =
                    " WHERE sort_time "
                            + (history ? "<" : ">")
                            + " ? OR (sort_time = ? AND (created_at, appointment_id) > (?, CAST(?"
                            + " AS UNSIGNED)))";
            args.add(sortTime);
            args.add(sortTime);
            args.add(utc(instant(key[1])));
            args.add(id(key[2]));
        }
        String sql =
                "WITH filtered AS (SELECT a.appointment_id, a.created_at, "
                        + sort
                        + """
                         AS sort_time FROM appointment a LEFT JOIN appointment_revision p
                           ON p.appointment_id=a.appointment_id AND p.revision_kind='change'
                          AND p.revision_status='pending' AND p.change_deadline_at>UTC_TIMESTAMP(3)
                        WHERE a.store_id=? AND
                        """
                        + filter
                        + ") SELECT appointment_id, sort_time, created_at FROM filtered"
                        + seek
                        + " ORDER BY sort_time "
                        + (history ? "DESC" : "ASC")
                        + ", created_at ASC, appointment_id ASC LIMIT ?";
        args.add(limit + 1);
        var ids = db.rows(sql, args.toArray());
        String next = null;
        if (ids.size() > limit) {
            var last = ids.get(limit - 1);
            next =
                    pages.cursor(
                            last.get("sort_time")
                                    + "~"
                                    + last.get("created_at")
                                    + "~"
                                    + last.get("appointment_id"),
                            scope);
        }
        var items =
                ids.stream()
                        .limit(limit)
                        .map(
                                item ->
                                        detail(
                                                actor.store(),
                                                item.get("appointment_id").toString(),
                                                null,
                                                "staffList"))
                        .toList();
        return map("items", items, "next_cursor", next);
    }
}
