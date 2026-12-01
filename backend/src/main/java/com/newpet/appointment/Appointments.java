package com.newpet.appointment;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;

import org.springframework.stereotype.Component;

import java.time.*;
import java.util.*;

@Component
public class Appointments {
    private final Data db;
    private final Writes writes;
    private final AppointmentViews views;
    static final ZoneId SHANGHAI = ZoneId.of("Asia/Shanghai");

    private final AppointmentExpiry expiry;

    Appointments(Data db, Writes writes, AppointmentViews views, AppointmentExpiry expiry) {
        this.expiry = expiry;
        this.db = db;
        this.writes = writes;
        this.views = views;
    }

    Map<String, Object> shop(String store) {
        return db.one(
                """
SELECT store_business_hours hours,store_temporary_closures closures FROM store
WHERE store_id=? AND store_status='active' AND store_profile_activated_at IS NOT NULL FOR SHARE
""",
                store);
    }

    void bookable(Map<String, Object> shop, Instant start) {
        if (!start.isAfter(db.now())) throw new Fault(422, "TIME_WINDOW_CLOSED");
        var local = start.atZone(SHANGHAI);
        boolean open = false;
        for (var window : db.decode(shop.get("hours"))) {
            LocalTime from = LocalTime.parse(window.path("local_start").asText());
            LocalTime until = LocalTime.parse(window.path("local_end").asText());
            if (window.path("weekday").asInt() == local.getDayOfWeek().getValue()
                    && !local.toLocalTime().isBefore(from)
                    && local.toLocalTime().isBefore(until)) open = true;
        }
        for (var closure : db.decode(shop.get("closures")))
            if (!start.isBefore(instant(closure.path("starts_at").asText()))
                    && start.isBefore(instant(closure.path("ends_at").asText()))) open = false;
        if (!open) throw new Fault(422, "STORE_NOT_OPEN");
    }

    private String customer(String store, String user) {
        var bound =
                db.rows(
                        "SELECT customer_id FROM store_customer WHERE store_id=? AND"
                                + " platform_user_id=? AND binding_state='bound' FOR UPDATE",
                        store,
                        user);
        if (!bound.isEmpty()) return bound.getFirst().get("customer_id").toString();
        String mobile =
                db.one(
                                "SELECT verified_mobile FROM platform_user WHERE platform_user_id=?"
                                        + " FOR UPDATE",
                                user)
                        .get("verified_mobile")
                        .toString();
        String national = mobile.startsWith("+86") ? mobile.substring(3) : mobile;
        if (!db.rows(
                        "SELECT 1 FROM store_customer WHERE store_id=? AND customer_contact_mobile"
                                + " IN (?,?) FOR UPDATE",
                        store,
                        mobile,
                        national)
                .isEmpty()) throw new Fault(409, "CUSTOMER_LINK_REQUIRED");
        db.write(
                """
INSERT INTO store_customer(store_id,platform_user_id,customer_name,customer_contact_mobile,binding_state,created_at)
VALUES(?,?,?,?,'bound',UTC_TIMESTAMP(3))
""",
                store,
                user,
                "顾客" + mobile.substring(mobile.length() - 4),
                mobile);
        return db.lastId();
    }

    private record Line(String pet, String service) {}

    public Map<String, Object> submit(
            Sessions.Actor actor, String store, JsonNode body, String key, String request) {
        fields(
                body,
                "appointment_type",
                "requested_start_at",
                "boarding_checkout_at",
                "special_request",
                "items");
        String type = text(body, "appointment_type", 16);
        if (!Set.of("wash", "groom", "boarding").contains(type)) throw Fault.bad();
        boolean boarding = type.equals("boarding");
        if (boarding != body.hasNonNull("boarding_checkout_at")) throw Fault.bad();
        Instant start = instant(text(body, "requested_start_at", 64));
        Instant end = boarding ? instant(text(body, "boarding_checkout_at", 64)) : null;
        if (end != null && !end.isAfter(start)) throw new Fault(422, "CHECKOUT_TIME_INVALID");
        String note =
                body.hasNonNull("special_request") ? text(body, "special_request", 500) : null;
        var items = body.path("items");
        if (!items.isArray() || items.isEmpty() || items.size() > 20) throw Fault.bad();
        var lines = new ArrayList<Line>();
        var unique = new HashSet<String>();
        for (var item : items) {
            fields(item, "pet_id", "service_item_id");
            String pet = id(text(item, "pet_id", 20));
            if (!unique.add(pet) || boarding == item.hasNonNull("service_item_id"))
                throw Fault.bad();
            lines.add(new Line(pet, boarding ? null : id(text(item, "service_item_id", 20))));
        }
        var shop = shop(store);
        String customer = customer(store, actor.user());
        var owned = new HashMap<String, Map<String, Object>>();
        for (String pet : unique.stream().sorted().toList())
            owned.put(
                    pet,
                    db.one(
                            "SELECT pet_name,species,breed FROM owner_pet WHERE platform_user_id=?"
                                    + " AND owner_pet_id=? FOR SHARE",
                            actor.user(),
                            pet));
        var normalized =
                map(
                        "type",
                        type,
                        "start",
                        start.toString(),
                        "end",
                        end == null ? null : end.toString(),
                        "items",
                        lines,
                        "note",
                        note);
        return writes.once(
                actor,
                store,
                "appointment.create",
                null,
                key,
                normalized,
                request,
                null,
                () -> {
                    bookable(shop, start);
                    db.write(
                            """
INSERT INTO appointment(store_id,customer_id,appointment_type,appointment_status,requested_start_at,
    expected_checkout_at,special_request,created_at) VALUES(?,?,?,'pending',?,?,?,UTC_TIMESTAMP(3))
""",
                            store,
                            customer,
                            boarding ? "boarding" : "wash_groom",
                            utc(start),
                            end == null ? null : utc(end),
                            note);
                    String appointment = db.lastId();
                    db.write(
                            """
INSERT INTO appointment_revision(store_id,customer_id,appointment_id,base_appointment_version,revision_kind,
    revision_status,proposed_start_at,proposed_checkout_at,initiated_by_type,initiated_by_id,created_at)
VALUES(?,?,?,1,'initial','pending',?,?,'customer',?,UTC_TIMESTAMP(3))
""",
                            store,
                            customer,
                            appointment,
                            utc(start),
                            end == null ? null : utc(end),
                            actor.user());
                    String revision = db.lastId();
                    int number = 0;
                    for (Line line : lines) {
                        var pet = owned.get(line.pet());
                        db.write(
                                """
INSERT INTO store_pet(store_id,customer_id,owner_pet_id,owner_platform_user_id,pet_name,species,breed,created_at)
VALUES(?,?,?,?,?,?,?,UTC_TIMESTAMP(3)) ON DUPLICATE KEY UPDATE store_pet_id=store_pet_id
""",
                                store,
                                customer,
                                line.pet(),
                                actor.user(),
                                pet.get("pet_name"),
                                pet.get("species"),
                                pet.get("breed"));
                        var local =
                                db.one(
                                        """
SELECT store_pet_id FROM store_pet WHERE store_id=? AND customer_id=? AND owner_pet_id=?
AND owner_platform_user_id=? AND archived_at IS NULL FOR SHARE
""",
                                        store,
                                        customer,
                                        line.pet(),
                                        actor.user());
                        String snapshot = null;
                        if (!boarding) {
                            var service =
                                    db.one(
                                            """
SELECT service_item_name,business_item_category,CAST(reference_price AS CHAR) reference_price
FROM service_item WHERE store_id=? AND service_item_id=? AND service_item_enabled AND business_item_category=? FOR SHARE
""",
                                            store,
                                            line.service(),
                                            type);
                            service.put("appointment_type", type);
                            snapshot = db.encode(service);
                        }
                        db.write(
                                """
INSERT INTO appointment_revision_item(store_id,customer_id,appointment_revision_id,line_no,store_pet_id,
  service_item_id,service_item_snapshot) VALUES(?,?,?,?,?,?,?)
""",
                                store,
                                customer,
                                revision,
                                ++number,
                                local.get("store_pet_id"),
                                line.service(),
                                snapshot);
                    }
                    return views.detail(store, appointment, actor.user(), "summary");
                });
    }

    public Map<String, Object> confirm(
            Sessions.Actor actor, String appointment, JsonNode body, String key, String request) {
        fields(body, "appointment_version", "audit_reason");
        String version = id(text(body, "appointment_version", 20));
        String reason = null;
        if (body.hasNonNull("audit_reason")) {
            if (!body.get("audit_reason").isTextual()
                    || body.get("audit_reason").asText().length() > 255) throw Fault.bad();
            reason = body.get("audit_reason").asText().strip();
            if (reason.isEmpty()) reason = null;
        }
        String store = actor.store();
        var shop = shop(store);
        var row =
                db.one(
                        """
SELECT appointment_status,CAST(appointment_version AS CHAR) version,requested_start_at FROM appointment
WHERE store_id=? AND appointment_id=? FOR UPDATE
""",
                        store,
                        appointment);
        return writes.once(
                actor,
                store,
                "appointment.confirm",
                appointment,
                key,
                map("appointment_version", version, "audit_reason", reason),
                request,
                reason,
                () -> {
                    if (!version.equals(row.get("version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    if (!"pending".equals(row.get("appointment_status")))
                        throw new Fault(409, "STATE_CONFLICT");
                    bookable(shop, Instant.parse(row.get("requested_start_at").toString()));
                    expiry.closeExpiredChange(store, appointment);
                    int revised =
                            db.write(
                                    """
UPDATE appointment_revision SET revision_status='accepted' WHERE store_id=? AND appointment_id=?
AND revision_kind='initial' AND revision_status='pending'
""",
                                    store,
                                    appointment);
                    if (revised != 1) throw new Fault(409, "STATE_CONFLICT");
                    int updated =
                            db.write(
                                    """
UPDATE appointment SET appointment_status='confirmed',confirmed_start_at=requested_start_at,
  appointment_version=appointment_version+1 WHERE store_id=? AND appointment_id=? AND appointment_version=?
  AND appointment_status='pending' AND requested_start_at>UTC_TIMESTAMP(3)
""",
                                    store,
                                    appointment,
                                    version);
                    if (updated != 1) throw new Fault(409, "STATE_CONFLICT");
                    return views.detail(store, appointment, null, "summary");
                });
    }
}
