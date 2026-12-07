package com.newpet.boarding;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import com.newpet.order.OrderViews;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class BoardingAdmission {
    private final Data db;
    private final Writes writes;
    private final OrderViews orders;
    private final BoardingMedia media;

    BoardingAdmission(Data db, Writes writes, OrderViews orders, BoardingMedia media) {
        this.db = db;
        this.writes = writes;
        this.orders = orders;
        this.media = media;
    }

    private record Intake(String pet, BigDecimal rate, Instant start, Instant expected,
                          Map<String, Object> details, List<String> healthMedia) {}

    public Map<String, Object> create(Actor actor, JsonNode input, String key, String request) {
        fields(input, "customer_id", "items");
        String customer = version(input, "customer_id");
        return writes.recorded(actor, actor.store(), "boarding.admit", null, key, input, request, null,
                "consumption_order", null, result -> ((Map<?, ?>)result.get("order")).get("order_id").toString(),
                () -> admit(actor, customer, null, input.path("items")), ignored -> {});
    }

    // The caller holds the confirmed appointment lock and records the same transaction's receipt.
    public Map<String, Object> fromAppointment(Actor actor, String customer, String appointment, JsonNode items) {
        return admit(actor, customer, appointment, items);
    }

    private Map<String, Object> admit(Actor actor, String customer, String appointment, JsonNode items) {
        if (!items.isArray() || items.isEmpty() || items.size() > 20) throw Fault.bad();
        String store = actor.store();
        db.one("""
SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=? FOR UPDATE
""", store, customer);
        var pets = new TreeMap<String, Intake>();
        Instant now = db.now();
        for (JsonNode row : items) {
            Intake item = parse(row, now);
            if (pets.putIfAbsent(item.pet(), item) != null) throw Fault.bad();
        }
        if (appointment != null) {
            var booked = db.rows("""
SELECT CAST(i.store_pet_id AS CHAR) pet
FROM appointment_revision_item i WHERE i.store_id=? AND i.customer_id=? AND i.appointment_revision_id=(
   SELECT MAX(appointment_revision_id) FROM appointment_revision
   WHERE store_id=? AND customer_id=? AND appointment_id=? AND revision_status='accepted')
""", store, customer, store, customer, appointment);
            var reservedPets = new HashSet<>(booked.stream().map(row -> row.get("pet").toString()).toList());
            if (!pets.keySet().equals(reservedPets)) throw new Fault(409, "STATE_CONFLICT");
        }
        for (String pet : pets.keySet()) {
            db.one("""
SELECT store_pet_id FROM store_pet
WHERE store_id=? AND customer_id=? AND store_pet_id=? AND archived_at IS NULL FOR UPDATE
""", store, customer, pet);
            if (!db.rows("""
SELECT boarding_id FROM boarding_stay
WHERE store_id=? AND in_store_pet_guard=? FOR UPDATE
""", store, pet).isEmpty()) throw new Fault(409, "STATE_CONFLICT");
        }
        db.write("""
INSERT INTO consumption_order(store_id,customer_id,appointment_id,order_type,order_status,
  source_channel,order_performance_staff_id,occurred_at,created_at)
VALUES(?,?,?,'boarding','open',?,?,?,UTC_TIMESTAMP(3))
""", store, customer, appointment, appointment == null ? "walk_in" : "mini_program", actor.staff(),
                utc(pets.values().stream().map(Intake::start).min(Comparator.naturalOrder()).orElseThrow()));
        String order = db.lastId();
        for (Intake item : pets.values()) {
            db.write("""
INSERT INTO consumption_order_item(store_id,order_id,customer_id,store_pet_id,item_kind,
  requested_quantity,confirmed_quantity,item_original_unit_price,item_snapshot)
VALUES(?,?,?,?,'boarding',1,1,?,?)
""", store, order, customer, item.pet(), item.rate(), db.encode(map("item_name", "寄养")));
            String orderItem = db.lastId();
            db.write("""
INSERT INTO boarding_stay(store_id,order_id,order_item_id,customer_id,store_pet_id,boarding_status,
  check_in_at,expected_checkout_at,intake_details)
VALUES(?,?,?,?,?,'in_store',?,?,?)
""", store, order, orderItem, customer, item.pet(), utc(item.start()), utc(item.expected()), db.encode(item.details()));
            String stay = db.lastId();
            media.replace(store, stay, "boarding_stay", "boarding_health", item.healthMedia());
            writes.event(store, "boarding.check_in", stay, "1",
                    map("boarding_id", stay, "order_id", order, "customer_id", customer));
        }
        if (appointment != null) {
            db.write("""
UPDATE appointment_revision SET revision_status='withdrawn'
WHERE store_id=? AND appointment_id=? AND revision_status='pending'
""", store, appointment);
            db.write("""
UPDATE appointment SET appointment_status='completed',appointment_version=appointment_version+1
WHERE store_id=? AND appointment_id=?
""", store, appointment);
        }
        return orders.detail(store, order, null);
    }

    private static Intake parse(JsonNode input, Instant now) {
        fields(input, "pet_id", "item_original_unit_price", "check_in_at", "expected_checkout_at",
                "boarding_admission_check_status", "boarding_admission_notes", "boarding_admission_decision",
                "boarding_location_label", "boarding_belongings", "boarding_health_material_status",
                "boarding_health_material_refs", "special_care");
        String pet = version(input, "pet_id");
        BigDecimal price = positiveMoney(input, "item_original_unit_price");
        Instant start = instant(text(input, "check_in_at", 64)), expected = instant(text(input, "expected_checkout_at", 64));
        if (start.isAfter(now) || !expected.isAfter(start) || utc(start).getYear() < 1000
                || utc(expected).getYear() > 9999) throw Fault.bad();
        String check = text(input, "boarding_admission_check_status", 24);
        if (!Set.of("no_obvious_issue", "abnormal", "unable_to_check").contains(check)
                || !"accepted".equals(text(input, "boarding_admission_decision", 16))) throw Fault.bad();
        String note = input.has("boarding_admission_notes") ? text(input, "boarding_admission_notes", 500) : null;
        if (!"no_obvious_issue".equals(check) && note == null) throw new Fault(422, "CHECK_REQUIRED");
        var details = map("boarding_admission_check_status", check, "boarding_admission_decision", "accepted",
                "boarding_admission_notes", note);
        for (String field : List.of("boarding_location_label", "special_care", "boarding_health_material_status")) {
            if (!input.has(field)) continue;
            String value = text(input, field, field.equals("special_care") ? 1000 : 64);
            if (field.equals("boarding_health_material_status")
                    && !Set.of("provided", "not_provided", "unverified").contains(value)) throw Fault.bad();
            details.put(field, value);
        }
        var belongings = new LinkedHashSet<String>();
        if (input.has("boarding_belongings")) {
            var list = input.path("boarding_belongings");
            var allowed = Set.of("food", "bowl", "bed", "leash", "toy", "medicine");
            if (!list.isArray() || list.size() > 6) throw Fault.bad();
            for (var entry : list)
                if (!entry.isTextual() || !allowed.contains(entry.textValue()) || !belongings.add(entry.textValue()))
                    throw Fault.bad();
        }
        details.put("boarding_belongings", belongings);
        return new Intake(pet, price, start, expected, details, BoardingMedia.ids(input, "boarding_health_material_refs"));
    }
}
