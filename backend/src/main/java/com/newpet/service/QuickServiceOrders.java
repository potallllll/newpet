package com.newpet.service;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.appointment.AppointmentActions;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import com.newpet.order.OrderViews;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class QuickServiceOrders {
    private record Line(String pet, String service, BigDecimal price, JsonNode checks) {}
    private final Data db;
    private final Writes writes;
    private final OrderViews orders;
    private final AppointmentOrderLines lines;
    private final AppointmentActions appointments;

    QuickServiceOrders(Data db, Writes writes, OrderViews orders, AppointmentOrderLines lines,
                       AppointmentActions appointments) {
        this.db = db;
        this.writes = writes;
        this.orders = orders;
        this.lines = lines;
        this.appointments = appointments;
    }

    Map<String, Object> item(String store, String item) {
        var row = db.one("""
SELECT CAST(service_item_id AS CHAR) service_item_id,business_item_category,service_item_name,
  CAST(reference_price AS CHAR) reference_price,CAST(service_item_version AS CHAR) service_item_version,service_item_enabled
FROM service_item WHERE store_id=? AND service_item_id=? FOR UPDATE
""", store, item);
        if (!Boolean.TRUE.equals(row.remove("service_item_enabled"))) throw new Fault(409, "STATE_CONFLICT");
        return row;
    }

    String insertLine(String store, Object customer, String order, Object pet, BigDecimal price,
                      Map<String, Object> item) {
        return lines.insertLine(store, customer, order, map(
                "store_pet_id", pet, "service_item_id", item.get("service_item_id"),
                "price", price, "service_item_snapshot", db.encode(item)));
    }

    public Map<String, Object> create(Actor actor, JsonNode input, String key, String request) {
        fields(input, "customer_id", "entry_kind", "items", "match_token", "different_visit_confirmed");
        String store = actor.store(), customer = version(input, "customer_id");
        String entry = text(input, "entry_kind", 16);
        if (!Set.of("temporary", "member").contains(entry)) throw Fault.bad();
        if (input.has("different_visit_confirmed") && !input.path("different_visit_confirmed").isBoolean())
            throw Fault.bad();
        String token = input.has("match_token") ? text(input, "match_token", 512) : null;
        if (token != null && !token.matches("\\S+")) throw Fault.bad();
        var rows = input.path("items");
        if (!rows.isArray() || rows.isEmpty() || rows.size() > 20) throw Fault.bad();
        var pets = new TreeSet<String>();
        var selected = new ArrayList<Line>();
        var breeds = new HashMap<String, String>();
        for (var row : rows) {
            fields(row, "pet_id", "service_item_id", "item_original_unit_price", "pre_service_check_items", "pet_breed");
            String pet = version(row, "pet_id"), service = version(row, "service_item_id");
            if (!pets.add(pet) || row.path("pre_service_check_items").isNull()) throw Fault.bad();
            if (row.has("pet_breed")) breeds.put(pet, text(row, "pet_breed", 64).strip());
            selected.add(new Line(pet, service, money(row, "item_original_unit_price"),
                    row.get("pre_service_check_items")));
        }
        var profile = db.one("""
SELECT customer_contact_mobile,customer_contact_wechat FROM store_customer
WHERE store_id=? AND customer_id=? FOR UPDATE
""", store, customer);
        return writes.recorded(actor, store, "service.quick_order", null, key, input, request, null,
                "consumption_order", null, receipt -> ((Map<?, ?>) receipt.get("order")).get("order_id").toString(),
                () -> {
                    if (profile.values().stream().allMatch(value -> value == null || value.toString().isBlank()))
                        throw Fault.bad();
                    for (String pet : pets) ensureBreed(actor, store, customer, pet, breeds.get(pet), request);
                    var items = new HashMap<String, Map<String, Object>>();
                    selected.stream().map(Line::service).distinct().sorted()
                            .forEach(id -> items.put(id, item(store, id)));
                    String orderType = null;
                    for (var line : selected) {
                        String category = items.get(line.service()).get("business_item_category").toString();
                        String kind = category.equals("other") ? "independent_care" : "wash_groom";
                        if (orderType != null && !orderType.equals(kind)) throw new Fault(409, "STATE_CONFLICT");
                        orderType = kind;
                        ServiceChecks.before(line.checks(), category);
                    }
                    appointments.verifyQuickMatch(actor, customer, pets, token,
                            input.path("different_visit_confirmed").asBoolean());
                    if ("independent_care".equals(orderType)) {
                        for (var line : selected)
                            ActiveCare.creatingIndependent(db, store, line.pet(), line.service());
                    }
                    BigDecimal total = selected.stream().map(Line::price).reduce(BigDecimal.ZERO, BigDecimal::add);
                    if (total.precision() > 19) throw Fault.bad();
                    db.write("""
INSERT INTO consumption_order(store_id,customer_id,order_type,order_status,source_channel,
  order_performance_staff_id,occurred_at,created_at)
VALUES(?,?,?,'open','walk_in',?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""", store, customer, orderType, actor.staff());
                    String order = db.lastId();
                    for (var line : selected) {
                        var item = items.get(line.service());
                        String orderItem = insertLine(store, customer, order, line.pet(), line.price(), item);
                        db.write("""
INSERT INTO service_record(store_id,order_id,order_item_id,store_pet_id,service_type,service_internal_status,
  service_started_at,service_started_by,start_check)
VALUES(?,?,?,?,?,'in_progress',UTC_TIMESTAMP(3),?,?)
""", store, order, orderItem, line.pet(), item.get("business_item_category"), actor.staff(), db.encode(line.checks()));
                        String service = db.lastId();
                        db.write("""
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,'service.start',?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""", store, "service.start:" + service + ":1", service, db.encode(map(
                                "store_id", store, "customer_id", customer, "order_id", order,
                                "service_record_id", service, "service_record_version", "1", "message_priority", "normal")));
                    }
                    db.write("""
INSERT INTO order_settlement(store_id,order_id,settlement_scope,settlement_status,
  original_receivable_amount,final_receivable_amount,created_at)
VALUES(?,?,'whole_order','pending',?,?,UTC_TIMESTAMP(3))
""", store, order, total, total);
                    return orders.detail(store, order, null);
                }, ignored -> {});
    }

    private void ensureBreed(Actor actor, String store, String customer, String pet, String supplied, String request) {
        var row = db.one("""
SELECT breed FROM store_pet WHERE store_id=? AND customer_id=? AND store_pet_id=? AND archived_at IS NULL FOR UPDATE
""", store, customer, pet);
        String old = (String) row.get("breed");
        if (old != null && !old.isBlank()) {
            if (supplied != null && !old.strip().equals(supplied)) throw new Fault(409, "STATE_CONFLICT");
            return;
        }
        if (supplied == null) throw Fault.bad();
        db.write("""
UPDATE store_pet SET breed=? WHERE store_id=? AND customer_id=? AND store_pet_id=?
""", supplied, store, customer, pet);
        db.write("""
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,
  old_state,new_state,related_request_id,audit_created_at)
VALUES(?,?,?,'store_pet.complete_breed','store_pet',?,?,?,?,UTC_TIMESTAMP(3))
""", store, "merchant_owner".equals(actor.role()) ? "owner" : "staff", actor.staff(), pet,
                db.encode(map("pet_breed", old)), db.encode(map("pet_breed", supplied)), request);
    }
}
