package com.newpet.boarding;

import static com.newpet.core.Data.id;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.core.*;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
class BoardingMedia {
    private final Data db;

    BoardingMedia(Data db) { this.db = db; }

    static List<String> ids(JsonNode input, String field) {
        if (!input.has(field)) return List.of();
        var values = input.path(field);
        if (!values.isArray() || values.size() > 20) throw Fault.bad();
        var ids = new LinkedHashSet<String>();
        for (var value : values)
            if (!ids.add(id(value.textValue()))) throw Fault.bad();
        return List.copyOf(ids);
    }

    void replace(String store, String resource, String kind, String purpose, List<String> ids) {
        var attached = db.rows("""
SELECT CAST(private_media_id AS CHAR) media FROM private_media_attachment
WHERE scope_kind='store' AND scope_id=? AND media_purpose=? AND resource_kind=? AND resource_id=?
  AND detached_at IS NULL
""", store, purpose, kind, resource);
        var wanted = new TreeSet<>(ids);
        var existing = new HashSet<>(attached.stream().map(row -> row.get("media").toString()).toList());
        var touched = new TreeSet<>(existing);
        touched.addAll(wanted);
        for (String media : touched) {
            if (wanted.contains(media)) {
                db.one("""
SELECT private_media_id FROM private_media
WHERE private_media_id=? AND scope_kind='store' AND scope_id=? AND store_id=?
  AND media_purpose=? AND media_state='verified' FOR UPDATE
""", media, store, store, purpose);
                var owner = db.rows("""
SELECT resource_kind,CAST(resource_id AS CHAR) resource FROM private_media_attachment
WHERE private_media_id=? AND detached_at IS NULL FOR UPDATE
""", media);
                if (owner.stream().anyMatch(a -> !kind.equals(a.get("resource_kind")) || !resource.equals(a.get("resource"))))
                    throw Fault.missing();
                if (!existing.contains(media)) db.write("""
INSERT INTO private_media_attachment(private_media_id,scope_kind,scope_id,media_purpose,
  resource_kind,resource_id,resource_slot,attached_at)
VALUES(?,'store',?,?,?,?,?,UTC_TIMESTAMP(3))
""", media, store, purpose, kind, resource, media);
            } else {
                db.write("""
UPDATE private_media_attachment SET detached_at=UTC_TIMESTAMP(3)
WHERE private_media_id=? AND scope_kind='store' AND scope_id=? AND media_purpose=?
  AND resource_kind=? AND resource_id=? AND detached_at IS NULL
""", media, store, purpose, kind, resource);
            }
        }
    }
}
