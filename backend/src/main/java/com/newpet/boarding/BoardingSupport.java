package com.newpet.boarding;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.core.*;
import java.math.BigDecimal;
import java.time.*;
import java.time.temporal.ChronoUnit;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class BoardingSupport {
    final Data db;
    BoardingSupport(Data db) { this.db = db; }

    static List<JsonNode> items(JsonNode node, int min, int max) {
        if (node == null || !node.isArray() || node.size() < min || node.size() > max) throw Fault.bad();
        var items = new ArrayList<JsonNode>();
        node.forEach(items::add);
        return items;
    }

    static String option(JsonNode input, String key, Set<String> allowed) {
        String value = text(input, key, 64);
        if (!allowed.contains(value)) throw Fault.bad();
        return value;
    }

    static String optionalText(JsonNode input, String key, int size) {
        return input.has(key) ? text(input, key, size) : null;
    }

    static List<String> ids(JsonNode input, String key) {
        if (!input.has(key)) return List.of();
        var refs = new LinkedHashSet<String>();
        for (var n : items(input.get(key), 0, 20)) {
            if (!n.isTextual() || !refs.add(id(n.textValue()))) throw Fault.bad();
        }
        return List.copyOf(refs);
    }

    static Writes.CanonicalRequest withReason(JsonNode body, String value) {
        ObjectNode canonical = body.deepCopy();
        if (value == null) canonical.remove("audit_reason"); else canonical.put("audit_reason", value);
        return new Writes.CanonicalRequest(canonical, body);
    }

    static final Set<String> TYPES = Set.of("feeding", "walking", "cage_cleaning", "other");
    static final Set<String> VISIBILITY = Set.of("customer_visible", "store_internal");
    static final Comparator<String> ID_ORDER = Comparator.comparingInt(String::length).thenComparing(Comparator.naturalOrder());
    static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");

    // Label each instant by its most recent 03:00 in the store's business timezone.
    private static LocalDate cutoffDate(Instant time) {
        var local = time.atZone(ZONE);
        return local.toLocalTime().isBefore(LocalTime.of(3, 0)) ? local.toLocalDate().minusDays(1) : local.toLocalDate();
    }

    public static int nights(Instant from, Instant to) {
        if (to.isBefore(from)) throw new Fault(422, "CHECKOUT_TIME_INVALID");
        return Math.toIntExact(ChronoUnit.DAYS.between(cutoffDate(from), cutoffDate(to)));
    }

    static BigDecimal checkedAmount(BigDecimal amount) {
        if (amount.signum() < 0 || amount.precision() - amount.scale() > 17) throw Fault.bad();
        return amount;
    }

    void event(String store, String kind, String resource, Object version, Map<String,Object> payload) {
        db.write("""
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,?,?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""", store, kind + ":" + resource + ":" + version, kind, resource, db.encode(payload));
    }

    // A media ID is not an entitlement. Bind verified assets to exactly one resource
    // and retain attachment history when an event is edited or an image is removed.
    void media(String store, String kind, String resource, String purpose, List<String> desired) {
        // Caller holds the resource's X-lock. Read old IDs without gap-locking another
        // resource, then lock the union in a global order before touching any association.
        var existing=db.rows("""
SELECT CAST(private_media_id AS CHAR) id FROM private_media_attachment
WHERE scope_kind='store' AND scope_id=? AND resource_kind=? AND resource_id=? AND media_purpose=? AND detached_at IS NULL
""",store,kind,resource,purpose);
        var all=new TreeSet<String>(ID_ORDER); all.addAll(desired);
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
