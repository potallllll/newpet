package com.newpet.catalog;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;

import org.springframework.stereotype.Component;

import java.util.*;

@Component
public class StoreCustomers {
    private final Data db;
    private final Writes writes;
    private final Pages pages;
    private static final String CUSTOMER =
            """
SELECT CAST(customer_id AS CHAR) customer_id,customer_name,customer_contact_mobile,customer_contact_wechat,
  CAST(row_version AS CHAR) row_version,binding_state customer_binding_status FROM store_customer WHERE store_id=?
""";
    private static final String PET =
            """
            SELECT CAST(store_pet_id AS CHAR) pet_id,pet_name,species pet_type,breed pet_breed
            FROM store_pet WHERE store_id=? AND customer_id=? AND archived_at IS NULL
            """;

    StoreCustomers(Data db, Writes writes, Pages pages) {
        this.db = db;
        this.writes = writes;
        this.pages = pages;
    }

    public Map<String, Object> detail(String store, String customer) {
        var row = db.one(CUSTOMER + " AND customer_id=?", store, customer);
        row.put("pets", db.rows(PET + " ORDER BY store_pet_id", store, customer));
        return row;
    }

    public Map<String, Object> list(String store, String query, String cursor, int limit) {
        if (query != null && (query.isEmpty() || query.codePointCount(0, query.length()) > 128))
            throw Fault.bad();
        String search = query == null ? "" : query.strip(),
                scope = "local-customers:" + store + ":" + search;
        String after = pages.after(cursor, scope);
        var rows =
                db.rows(
                        CUSTOMER
                                + """
AND customer_id>? AND (LOCATE(?,customer_name)>0 OR LOCATE(?,customer_contact_mobile)>0
  OR LOCATE(?,customer_contact_wechat)>0 OR EXISTS(SELECT 1 FROM store_pet p WHERE p.store_id=store_customer.store_id
    AND p.customer_id=store_customer.customer_id AND p.archived_at IS NULL AND LOCATE(?,p.pet_name)>0) OR ?='')
ORDER BY store_customer.customer_id LIMIT ?
""",
                        store,
                        after,
                        search,
                        search,
                        search,
                        search,
                        search,
                        limit + 1);
        var page = pages.page(rows, "customer_id", limit, scope);
        @SuppressWarnings("unchecked")
        var selected = (List<Map<String, Object>>) page.get("items");
        if (selected.isEmpty()) return page;
        var args = new ArrayList<Object>();
        args.add(store);
        selected.forEach(row -> args.add(row.get("customer_id")));
        var pets = new HashMap<Object, List<Map<String, Object>>>();
        for (var pet :
                db.rows(
                        """
SELECT CAST(customer_id AS CHAR) customer_id,CAST(store_pet_id AS CHAR) pet_id,pet_name,species pet_type,breed pet_breed
FROM store_pet WHERE store_id=? AND archived_at IS NULL AND customer_id IN (
"""
                                + String.join(",", Collections.nCopies(selected.size(), "?"))
                                + ") ORDER BY store_pet_id",
                        args.toArray()))
            pets.computeIfAbsent(pet.remove("customer_id"), unused -> new ArrayList<>()).add(pet);
        selected.forEach(
                row -> row.put("pets", pets.getOrDefault(row.get("customer_id"), List.of())));
        return page;
    }

    public Map<String, Object> create(Actor actor, JsonNode input, String key, String request) {
        fields(input, "customer_name", "customer_contact_mobile", "customer_contact_wechat");
        String store = actor.store(), name = text(input, "customer_name", 64).strip();
        String mobile =
                input.hasNonNull("customer_contact_mobile")
                        ? text(input, "customer_contact_mobile", 24).strip()
                        : null;
        String wechat =
                input.hasNonNull("customer_contact_wechat")
                        ? text(input, "customer_contact_wechat", 128).strip()
                        : null;
        if (mobile == null && wechat == null) throw Fault.bad();
        String national = mobile != null && mobile.startsWith("+86") ? mobile.substring(3) : mobile;
        String contact =
                national != null && national.matches("1[0-9]{10}") ? "+86" + national : mobile;
        return writes.recorded(
                actor,
                store,
                "customer.create",
                null,
                key,
                input,
                request,
                null,
                "store_customer",
                null,
                row -> row.get("customer_id").toString(),
                () -> {
                    if (contact != null
                            && !db.rows(
                                            "SELECT customer_id FROM store_customer WHERE"
                                                    + " store_id=? AND customer_contact_mobile IN"
                                                    + " (?,?)",
                                            store,
                                            contact,
                                            national)
                                    .isEmpty()) throw new Fault(409, "CUSTOMER_LINK_REQUIRED");
                    db.write(
                            """
INSERT INTO store_customer(store_id,customer_name,customer_contact_mobile,customer_contact_wechat,created_at)
VALUES(?,?,?,?,UTC_TIMESTAMP(3))
""",
                            store,
                            name,
                            contact,
                            wechat);
                    return detail(store, db.lastId());
                },
                ignored -> {});
    }

    public Map<String, Object> createPet(
            Actor actor, String customer, JsonNode input, String key, String request) {
        fields(input, "pet_name", "pet_type", "pet_breed");
        String name = text(input, "pet_name", 64).strip(),
                type = text(input, "pet_type", 8),
                breed = text(input, "pet_breed", 64).strip();
        if (!Set.of("cat", "dog", "other").contains(type)) throw Fault.bad();
        String store = actor.store();
        db.one(
                "SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=? FOR"
                    + " UPDATE",
                store,
                customer);
        return writes.recorded(
                actor,
                store,
                "store_pet.create",
                customer,
                key,
                input,
                request,
                null,
                "store_pet",
                null,
                row -> row.get("pet_id").toString(),
                () -> {
                    db.write(
                            """
INSERT INTO store_pet(store_id,customer_id,pet_name,species,breed,created_at)
VALUES(?,?,?,?,?,UTC_TIMESTAMP(3))
""",
                            store,
                            customer,
                            name,
                            type,
                            breed);
                    return db.one(PET + " AND store_pet_id=?", store, customer, db.lastId());
                },
                ignored -> {});
    }
}
