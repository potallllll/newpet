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
    private final ResourceMedia links;
    BoardingSupport(Data db, ResourceMedia links) { this.db = db; this.links = links; }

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
        return Writes.CanonicalRequest.withReason(canonical, body, "audit_reason");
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

    void media(String store, String kind, String resource, String purpose, List<String> desired) {
        links.replace(store,kind,resource,purpose,desired);
    }
}
