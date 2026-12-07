package com.newpet.core;

import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class ResourceMedia {
    private final Data db;
    ResourceMedia(Data db) { this.db=db; }

    // A media ID is not an entitlement. Bind verified assets to exactly one resource
    // and retain attachment history when an event is edited or an image is removed.
    public void replace(String store, String kind, String resource, String purpose, List<String> desired) {
        // Caller holds the resource's X-lock. Read old IDs without gap-locking another
        // resource, then lock the union in a global order before touching any association.
        var existing=db.rows("""
SELECT CAST(private_media_id AS CHAR) id FROM private_media_attachment
WHERE scope_kind='store' AND scope_id=? AND resource_kind=? AND resource_id=? AND media_purpose=? AND detached_at IS NULL
""",store,kind,resource,purpose);
        var all=new TreeSet<String>(Comparator.comparingInt(String::length).thenComparing(Comparator.naturalOrder())); all.addAll(desired);
        existing.forEach(r->all.add(r.get("id").toString()));
        for(String asset:all) {
            var file=db.one("""
SELECT media_state FROM private_media WHERE scope_kind='store' AND scope_id=? AND private_media_id=? AND media_purpose=?
FOR UPDATE
""",store,asset,purpose);
            if(desired.contains(asset) && !"verified".equals(file.get("media_state"))) throw Fault.missing();
        }
        for(String asset:all) {
            var active=db.rows("""
SELECT resource_kind,CAST(resource_id AS CHAR) resource_id FROM private_media_attachment
WHERE private_media_id=? AND scope_kind='store' AND scope_id=? AND media_purpose=? AND detached_at IS NULL FOR UPDATE
""",asset,store,purpose);
            if(!active.isEmpty()) {
                var owner=active.getFirst();
                if(!kind.equals(owner.get("resource_kind")) || !resource.equals(owner.get("resource_id")))
                    throw new Fault(409,"OBJECT_BINDING_CONFLICT");
                if(!desired.contains(asset)) db.write("""
UPDATE private_media_attachment SET detached_at=UTC_TIMESTAMP(3)
WHERE private_media_id=? AND scope_kind='store' AND scope_id=? AND resource_kind=? AND resource_id=? AND detached_at IS NULL
""",asset,store,kind,resource);
            } else if(desired.contains(asset)) db.write("""
INSERT INTO private_media_attachment(private_media_id,scope_kind,scope_id,media_purpose,resource_kind,resource_id,resource_slot,attached_at)
VALUES(?,'store',?,?,?,?,?,UTC_TIMESTAMP(3))
""",asset,store,purpose,kind,resource,asset);
        }
    }
}
