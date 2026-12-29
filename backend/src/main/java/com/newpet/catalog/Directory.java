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
SELECT CAST(store.store_id AS CHAR) store_id,store_name,store_address,store_front_photo_ref,
  pin.store_gcj02_latitude,pin.store_gcj02_longitude
FROM store LEFT JOIN store_geo_pin pin
  ON pin.pin_id=(SELECT MAX(p.pin_id) FROM store_geo_pin p WHERE p.store_id=store.store_id)
  AND pin.verified_profile_version=store.store_profile_version
  AND BINARY pin.verified_address=BINARY store.store_address
WHERE store_status='active'
""";

    public Map<String, Object> store(String id) {
        return db.one(STORE + " AND store.store_id=?", id);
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

    public Map<String, Object> editPet(
            Sessions.Actor actor, String pet, JsonNode input, String key, String request) {
        fields(
                input,
                "row_version",
                "pet_name",
                "pet_type",
                "pet_breed",
                "pet_avatar",
                "pet_birth_date",
                "pet_sex");
        String user = actor.user(), version = version(input, "row_version");
        var before = db.one(PET + " AND owner_pet_id=? FOR UPDATE", user, pet);
        com.fasterxml.jackson.databind.node.ObjectNode normalized = input.deepCopy();
        if (input.has("pet_name")) normalized.put("pet_name", text(input, "pet_name", 64).strip());
        return writes.recorded(
                actor,
                null,
                "pet.edit",
                pet,
                key,
                new Writes.CanonicalRequest(normalized, input),
                request,
                null,
                "owner_pet",
                before,
                row -> pet,
                () -> {
                    if (!version.equals(before.get("row_version")))
                        throw new Fault(409, "VERSION_CONFLICT");
                    String name =
                            input.has("pet_name")
                                    ? text(input, "pet_name", 64).strip()
                                    : before.get("pet_name").toString();
                    String type =
                            input.has("pet_type")
                                    ? text(input, "pet_type", 8)
                                    : before.get("pet_type").toString();
                    if (!Set.of("dog", "cat", "other").contains(type)) throw Fault.bad();
                    Object breed =
                            input.has("pet_breed")
                                    ? (input.hasNonNull("pet_breed")
                                            ? text(input, "pet_breed", 64)
                                            : null)
                                    : before.get("pet_breed");
                    var profile =
                            (com.fasterxml.jackson.databind.node.ObjectNode)
                                    db.decode(
                                            db.one(
                                                            "SELECT profile_json FROM owner_pet"
                                                                + " WHERE platform_user_id=? AND"
                                                                + " owner_pet_id=?",
                                                            user,
                                                            pet)
                                                    .get("profile_json"));
                    for (String prop : List.of("pet_birth_date", "pet_sex", "pet_avatar")) {
                        if (input.has(prop)) {
                            String value = null;
                            if (input.hasNonNull(prop))
                                value =
                                        switch (prop) {
                                            case "pet_birth_date" ->
                                                    date(text(input, prop, 10)).toString();
                                            case "pet_avatar" -> id(text(input, prop, 191));
                                            default -> text(input, prop, 24);
                                        };
                            if (value == null) profile.remove(prop);
                            else profile.put(prop, value);
                        }
                    }
                    String avatar = profile.path("pet_avatar").asText(null);
                    if (!Objects.equals(avatar, before.get("pet_avatar"))) {
                        if (avatar != null) {
                            db.one(
                                    """
SELECT private_media_id FROM private_media WHERE private_media_id=? AND scope_kind='user'
AND owner_user_id=? AND media_purpose='owner_pet' AND media_state='verified' FOR UPDATE
""",
                                    avatar,
                                    user);
                            if (!db.rows(
                                            "SELECT 1 FROM private_media_attachment WHERE"
                                                    + " private_media_id=? AND detached_at IS NULL",
                                            avatar)
                                    .isEmpty()) throw new Fault(409, "OBJECT_BINDING_CONFLICT");
                        }
                        db.write(
                                """
UPDATE private_media_attachment SET detached_at=UTC_TIMESTAMP(3) WHERE scope_kind='user' AND scope_id=?
  AND resource_kind='owner_pet' AND resource_id=? AND resource_slot='avatar' AND detached_at IS NULL
""",
                                user,
                                pet);
                        if (avatar != null)
                            db.write(
                                    """
INSERT INTO private_media_attachment(private_media_id,scope_kind,scope_id,media_purpose,resource_kind,
  resource_id,resource_slot,attached_at) VALUES(?,'user',?,'owner_pet','owner_pet',?,'avatar',UTC_TIMESTAMP(3))
""",
                                    avatar,
                                    user,
                                    pet);
                    }
                    db.write(
                            "UPDATE owner_pet SET"
                                + " pet_name=?,species=?,breed=?,profile_json=?,row_version=row_version+1"
                                + " WHERE platform_user_id=? AND owner_pet_id=?",
                            name,
                            type,
                            breed,
                            db.encode(profile),
                            user,
                            pet);
                    return db.one(PET + " AND owner_pet_id=?", user, pet);
                },
                ignored -> {});
    }
}
