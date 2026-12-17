package com.newpet.service;

import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

/** SVC-02: one live workflow for a care item, not a second workflow for a wash add-on. */
final class ActiveCare {
    private ActiveCare() {}

    // Quick creation already locks the selected pets in stable order before locking catalogue
    // items. Use the same pet as the serialization point for add-on, start and reopen.
    static void lockPet(Data db, String store, Object pet) {
        db.one("SELECT store_pet_id FROM store_pet WHERE store_id=? AND store_pet_id=? FOR UPDATE", store, pet);
    }

    static void creatingIndependent(Data db, String store, String pet, String item) {
        check(db, store, pet, true, Set.of(item));
    }

    static void addingToWash(Data db, String store, Map<String, Object> service, String item) {
        if ("in_progress".equals(service.get("service_internal_status")))
            check(db, store, service.get("pet_id"), false, Set.of(item));
    }

    static void enteringProgress(Data db, String store, Map<String, Object> service) {
        Object pet = service.get("pet_id");
        boolean independent = "other".equals(service.get("service_type"));
        // The caller holds the original order lock. The main line of a wash is not a care item.
        var ids = new HashSet<String>();
        for (var line : db.rows("""
SELECT CAST(order_item_id AS CHAR) line_id, CAST(service_item_id AS CHAR) item_id
FROM consumption_order_item
WHERE store_id=? AND order_id=? AND store_pet_id=? AND item_kind='service' AND service_item_id IS NOT NULL
""", store, service.get("order_id"), pet)) {
            if (independent == service.get("order_item_id").equals(line.get("line_id")))
                ids.add((String) line.get("item_id"));
        }
        if (ids.isEmpty()) return;
        lockPet(db, store, pet);
        check(db, store, pet, independent, ids);
    }

    // Only compare the opposite representation of the same item on the same pet. In particular,
    // do not infer a duplicate from customer, date, price or service name. Read committed under
    // the pet lock avoids taking a second order's locks in reverse order.
    private static void check(Data db, String store, Object pet, boolean independent, Set<String> items) {
        for (var line : db.rows("""
SELECT CAST(i.service_item_id AS CHAR) item_id
FROM service_record r JOIN consumption_order_item i
  ON i.store_id=r.store_id AND i.order_id=r.order_id AND i.store_pet_id=r.store_pet_id
WHERE r.store_id=? AND r.store_pet_id=? AND r.service_internal_status='in_progress'
  AND i.item_kind='service' AND i.service_item_id IS NOT NULL
  AND ((? AND r.service_type IN ('wash','groom') AND i.order_item_id<>r.order_item_id)
    OR (NOT ? AND r.service_type='other' AND i.order_item_id=r.order_item_id))
""", store, pet, independent, independent)) {
            if (items.contains(line.get("item_id"))) throw new Fault(409, "STATE_CONFLICT");
        }
    }
}
