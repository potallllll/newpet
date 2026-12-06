package com.newpet.catalog;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;

import org.springframework.stereotype.Component;

import java.time.*;
import java.util.*;

@Component
public class StoreSettings {
    private final Data db;
    private final Pages pages;
    private final Writes writes;
    private static final String ITEM =
            """
SELECT CAST(service_item_id AS CHAR) service_item_id,business_item_category,service_item_name,service_item_description,
       CAST(reference_price AS CHAR) reference_price,service_item_enabled,CAST(service_item_version AS CHAR) service_item_version
FROM service_item WHERE store_id=?
""";

    StoreSettings(Data db, Pages pages, Writes writes) {
        this.db = db;
        this.pages = pages;
        this.writes = writes;
    }

    public Map<String, Object> hours(String store, boolean published) {
        var row =
                db.one(
                        """
SELECT CAST(site_config_version AS CHAR) store_business_settings_version,store_business_hours,store_temporary_closures
FROM store WHERE store_id=? AND store_status='active'
""",
                        store);
        for (String field : List.of("store_business_hours", "store_temporary_closures"))
            row.put(field, db.decode(row.get(field)));
        if (published) row.remove("store_business_settings_version");
        return row;
    }

    private record Window(int day, String from, String to) {}

    private record Closure(Instant from, Instant to) {}

    public Map<String, Object> replace(Actor actor, JsonNode input, String key, String request) {
        fields(
                input,
                "store_business_settings_version",
                "store_business_hours",
                "store_temporary_closures");
        String version = version(input, "store_business_settings_version");
        var weekly = input.path("store_business_hours");
        var exceptional = input.path("store_temporary_closures");
        if (!weekly.isArray()
                || weekly.size() > 21
                || !exceptional.isArray()
                || exceptional.size() > 100) throw Fault.bad();
        var windows = new ArrayList<Window>();
        for (var value : weekly) {
            fields(value, "weekday", "local_start", "local_end");
            var day = value.path("weekday");
            String from = text(value, "local_start", 5), to = text(value, "local_end", 5);
            if (!day.isInt()
                    || day.intValue() < 1
                    || day.intValue() > 7
                    || !from.matches("([01][0-9]|2[0-3]):[0-5][0-9]")
                    || !to.matches("([01][0-9]|2[0-3]):[0-5][0-9]")
                    || from.compareTo(to) >= 0) throw Fault.bad();
            windows.add(new Window(day.intValue(), from, to));
        }
        windows.sort(Comparator.comparingInt(Window::day).thenComparing(Window::from));
        for (int i = 1; i < windows.size(); i++)
            if (windows.get(i - 1).day() == windows.get(i).day()
                    && windows.get(i - 1).to().compareTo(windows.get(i).from()) > 0)
                throw Fault.bad();
        var closures = new ArrayList<Closure>();
        for (var value : exceptional) {
            fields(value, "starts_at", "ends_at");
            Instant from = instant(text(value, "starts_at", 64)),
                    to = instant(text(value, "ends_at", 64));
            if (!to.isAfter(from)) throw Fault.bad();
            closures.add(new Closure(from, to));
        }
        closures.sort(Comparator.comparing(Closure::from));
        for (int i = 1; i < closures.size(); i++)
            if (closures.get(i - 1).to().isAfter(closures.get(i).from())) throw Fault.bad();
        var nextHours =
                windows.stream()
                        .map(
                                w ->
                                        map(
                                                "weekday",
                                                w.day(),
                                                "local_start",
                                                w.from(),
                                                "local_end",
                                                w.to()))
                        .toList();
        var nextClosures =
                closures.stream()
                        .map(
                                c ->
                                        map(
                                                "starts_at",
                                                c.from().toString(),
                                                "ends_at",
                                                c.to().toString()))
                        .toList();
        String store = actor.store();
        var before = hours(store, false);
        String hoursJson = db.encode(nextHours), closuresJson = db.encode(nextClosures);
        var updatedHours = db.decode(hoursJson);
        var updatedClosures = db.decode(closuresJson);
        return writes.recorded(
                actor,
                store,
                "store.business_settings",
                store,
                key,
                new Writes.CanonicalRequest(
                        map(
                                "store_business_settings_version",
                                version,
                                "store_business_hours",
                                nextHours,
                                "store_temporary_closures",
                                nextClosures),
                        input),
                request,
                null,
                "store",
                before,
                row -> store,
                () -> {
                    if (!version.equals(before.get("store_business_settings_version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    db.write(
                            """
UPDATE store SET store_business_hours=?,store_temporary_closures=?,site_config_version=site_config_version+1
WHERE store_id=?
""",
                            hoursJson,
                            closuresJson,
                            store);
                    for (var row :
                            db.rows(
                                    """
SELECT CAST(appointment_id AS CHAR) id,CAST(appointment_version AS CHAR) version,confirmed_start_at
FROM appointment WHERE store_id=? AND appointment_status='confirmed'
  AND confirmed_start_at>=UTC_TIMESTAMP(3) ORDER BY appointment_id
""",
                                    store)) {
                        Instant start = Instant.parse(row.get("confirmed_start_at").toString());
                        if (BusinessHours.isOpen(
                                        (JsonNode) before.get("store_business_hours"),
                                        (JsonNode) before.get("store_temporary_closures"),
                                        start)
                                && !BusinessHours.isOpen(updatedHours, updatedClosures, start)) {
                            String configVersion =
                                    new java.math.BigInteger(version)
                                            .add(java.math.BigInteger.ONE)
                                            .toString();
                            db.write(
                                    """
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,'appointment.business_hours_changed',?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""",
                                    store,
                                    "appointment.business_hours_changed:"
                                            + row.get("id")
                                            + ":"
                                            + configVersion,
                                    row.get("id"),
                                    db.encode(
                                            map(
                                                    "appointment_id",
                                                    row.get("id"),
                                                    "appointment_version",
                                                    row.get("version"),
                                                    "store_business_settings_version",
                                                    configVersion)));
                        }
                    }
                    return hours(store, false);
                },
                ignored -> {});
    }

    private static void category(String value) {
        if (!Set.of("wash", "groom", "other").contains(value)) throw Fault.bad();
    }

    public Map<String, Object> listItems(String store, String filter, String cursor, int limit) {
        var args = new ArrayList<Object>();
        args.add(store);
        String scope = "service-items:" + store + ":" + filter, where = "";
        if (filter != null) {
            category(filter);
            where = " AND business_item_category=?";
            args.add(filter);
        }
        args.add(pages.after(cursor, scope));
        args.add(limit + 1);
        return pages.page(
                db.rows(
                        ITEM
                                + where
                                + " AND service_item_id>? ORDER BY service_item.service_item_id"
                                + " LIMIT ?",
                        args.toArray()),
                "service_item_id",
                limit,
                scope);
    }

    public Map<String, Object> saveItem(
            Actor actor, String item, Boolean enabled, JsonNode input, String key, String request) {
        String store = actor.store(), action;
        var before =
                item == null
                        ? null
                        : db.one(ITEM + " AND service_item_id=? FOR UPDATE", store, item);
        if (enabled != null) {
            fields(input, "service_item_version");
            action = enabled ? "service_item.restore" : "service_item.disable";
        } else {
            if (item == null)
                fields(
                        input,
                        "business_item_category",
                        "service_item_name",
                        "service_item_description",
                        "reference_price");
            else
                fields(
                        input,
                        "business_item_category",
                        "service_item_name",
                        "service_item_description",
                        "reference_price",
                        "service_item_version");
            action = item == null ? "service_item.create" : "service_item.edit";
        }
        return writes.recorded(
                actor,
                store,
                action,
                item,
                key,
                input,
                request,
                null,
                "service_item",
                before,
                row -> row.get("service_item_id").toString(),
                () -> {
                    if (item != null
                            && !version(input, "service_item_version")
                                    .equals(before.get("service_item_version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    if (enabled != null) {
                        if (enabled.equals(before.get("service_item_enabled")))
                            throw new Fault(409, "STATE_CONFLICT");
                        db.write(
                                "UPDATE service_item SET"
                                    + " service_item_enabled=?,service_item_version=service_item_version+1"
                                    + " WHERE store_id=? AND service_item_id=?",
                                enabled,
                                store,
                                item);
                        return db.one(ITEM + " AND service_item_id=?", store, item);
                    }
                    String category = text(input, "business_item_category", 12),
                            name = text(input, "service_item_name", 100).strip();
                    category(category);
                    if (item == null
                            && input.has("service_item_description")
                            && input.get("service_item_description").isNull()) throw Fault.bad();
                    String description =
                            input.hasNonNull("service_item_description")
                                    ? text(input, "service_item_description", 500)
                                    : null;
                    var price = positiveMoney(input, "reference_price");
                    if (item == null) {
                        db.write(
                                """
INSERT INTO service_item(store_id,business_item_category,service_item_name,service_item_description,reference_price)
VALUES(?,?,?,?,?)
""",
                                store,
                                category,
                                name,
                                description,
                                price);
                        return db.one(ITEM + " AND service_item_id=?", store, db.lastId());
                    }
                    db.write(
                            """
UPDATE service_item SET business_item_category=?,service_item_name=?,service_item_description=?,reference_price=?,
    service_item_version=service_item_version+1 WHERE store_id=? AND service_item_id=?
""",
                            category,
                            name,
                            description,
                            price,
                            store,
                            item);
                    return db.one(ITEM + " AND service_item_id=?", store, item);
                },
                ignored -> {});
    }
}
