package com.newpet.catalog;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import com.newpet.core.Writes;

import org.springframework.stereotype.Component;

import java.util.*;

@Component
public class Directory {
    private final Data db;
    private final Pages pages;
    private final Writes writes;

    Directory(Data db, Pages pages, Writes writes) {
        this.db = db;
        this.pages = pages;
        this.writes = writes;
    }

    private static final String STORE =
            """
SELECT CAST(store_id AS CHAR) store_id,store_name,store_address,store_front_photo_ref FROM store
WHERE store_status='active' AND store_profile_activated_at IS NOT NULL
""";

    public Map<String, Object> store(String id) {
        return db.one(STORE + " AND store_id=?", id);
    }

    public Map<String, Object> stores(String cursor, int limit, String audience) {
        String scope = "stores:" + audience;
        return pages.page(
                db.rows(
                        STORE + " AND store.store_id>? ORDER BY store.store_id LIMIT ?",
                        pages.after(cursor, scope),
                        limit + 1),
                "store_id",
                limit,
                scope);
    }

    public Map<String, Object> services(String store, String cursor, int limit, String audience) {
        store(store);
        String scope = "services:" + audience + ":" + store;
        return pages.page(
                db.rows(
                        """
SELECT CAST(service_item_id AS CHAR) service_item_id,business_item_category service_category,service_item_name,
    service_item_description,CAST(reference_price AS CHAR) reference_price FROM service_item
WHERE store_id=? AND service_item_enabled AND business_item_category IN ('wash','groom') AND service_item_id>?
ORDER BY service_item.service_item_id LIMIT ?
""",
                        store,
                        pages.after(cursor, scope),
                        limit + 1),
                "service_item_id",
                limit,
                scope);
    }

    private static final String PET =
            """
SELECT CAST(owner_pet_id AS CHAR) pet_id,pet_name,species pet_type,breed pet_breed,CAST(row_version AS CHAR) row_version,
       profile_json->>'$.pet_avatar' pet_avatar,profile_json->>'$.pet_birth_date' pet_birth_date,
       profile_json->>'$.pet_sex' pet_sex FROM owner_pet WHERE platform_user_id=?
""";

    public Map<String, Object> pets(Sessions.Actor actor, String cursor, int limit) {
        String scope = "pets:" + actor.user();
        return pages.page(
                db.rows(
                        PET + " AND owner_pet_id>? ORDER BY owner_pet_id LIMIT ?",
                        actor.user(),
                        pages.after(cursor, scope),
                        limit + 1),
                "pet_id",
                limit,
                scope);
    }

    public Map<String, Object> createPet(
            Sessions.Actor actor, JsonNode input, String key, String request) {
        fields(
                input,
                "pet_name",
                "pet_type",
                "pet_breed",
                "pet_avatar",
                "pet_birth_date",
                "pet_sex");
        String name = text(input, "pet_name", 64).strip(), type = text(input, "pet_type", 8);
        if (!Set.of("dog", "cat", "other").contains(type)) throw Fault.bad();
        String breed = input.hasNonNull("pet_breed") ? text(input, "pet_breed", 64) : null;
        Map<String, Object> profile = new TreeMap<>();
        if (input.hasNonNull("pet_birth_date"))
            profile.put("pet_birth_date", date(text(input, "pet_birth_date", 10)).toString());
        if (input.hasNonNull("pet_sex")) profile.put("pet_sex", text(input, "pet_sex", 24));
        String avatar = input.hasNonNull("pet_avatar") ? id(text(input, "pet_avatar", 191)) : null;
        if (avatar != null) {
            db.one(
                    """
SELECT private_media_id FROM private_media WHERE private_media_id=? AND scope_kind='user'
AND owner_user_id=? AND media_purpose='owner_pet' AND media_state='verified' FOR UPDATE
""",
                    avatar,
                    actor.user());
            profile.put("pet_avatar", avatar);
        }
        return writes.once(
                actor,
                null,
                "pet.create",
                null,
                key,
                map("name", name, "type", type, "breed", breed, "profile", profile),
                request,
                null,
                () -> {
                    db.write(
                            """
INSERT INTO owner_pet(platform_user_id,pet_name,species,breed,profile_json,created_at)
VALUES(?,?,?,?,?,UTC_TIMESTAMP(3))
""",
                            actor.user(),
                            name,
                            type,
                            breed,
                            db.encode(profile));
                    String pet = db.lastId();
                    if (avatar != null) {
                        if (!db.rows(
                                        "SELECT 1 FROM private_media_attachment WHERE"
                                                + " private_media_id=? AND detached_at IS NULL FOR"
                                                + " UPDATE",
                                        avatar)
                                .isEmpty()) throw new Fault(409, "OBJECT_BINDING_CONFLICT");
                        db.write(
                                """
INSERT INTO private_media_attachment(private_media_id,scope_kind,scope_id,media_purpose,resource_kind,
    resource_id,resource_slot,attached_at) VALUES(?,'user',?,'owner_pet','owner_pet',?,'avatar',UTC_TIMESTAMP(3))
""",
                                avatar,
                                actor.user(),
                                pet);
                    }
                    return db.one(PET + " AND owner_pet_id=?", actor.user(), pet);
                });
    }
}
