package com.newpet.order;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectReader;
import com.fasterxml.jackson.databind.json.JsonMapper;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.sql.Timestamp;
import java.time.DateTimeException;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;

/**
 * Internal, unregistered reader of the existing system's expired online product order.
 * The caller must already hold current authority for the supplied store. This snapshot is not
 * authority to make a sale, record payment, or reserve stock. It says nothing about cash or
 * delivery outside this database. No locks or external I/O; do not use it as a write-time fence.
 */
final class ExpiredProductOriginalFacts {
    private static final int MAX_LINES = 100; // ProductOrders caps the original submission at 100.
    private static final ObjectReader AUDIT_ITEMS = JsonMapper.builder()
            .enable(DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY,
                    DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .build().reader();

    // Keep parent, audit, settlement, and all item evidence in a single consistent SELECT.
    // Do not filter away contradictory audit/settlement rows: duplicate line projections are rejected.
    private static final String SQL = """
 SELECT CAST(o.store_id AS CHAR) store_id, CAST(o.order_id AS CHAR) order_id,
   CAST(o.order_amount_version AS CHAR) order_version, o.order_hold_expires_at deadline,
   UTC_TIMESTAMP(3) observed_at,
   CAST(s.settlement_id AS CHAR) settlement_id, s.settlement_scope, s.settlement_status,
   (s.is_on_hold=FALSE AND s.settled_at IS NULL) settlement_clean,
   CAST(a.audit_log_id AS CHAR) audit_id, a.audit_created_at expired_recorded_at,
   a.actor_type, CAST(a.actor_id AS CHAR) audit_actor, a.audit_reason,
   a.old_state->>'$.order_amount_version' prior_version,
   a.new_state->>'$.order_amount_version' audit_version,
   a.old_state->>'$.order.customer_visible_status' prior_visible_status,
   a.new_state->>'$.order.customer_visible_status' audit_visible_status,
   a.old_state->>'$.order_hold_expires_at' prior_deadline,
   a.new_state->>'$.order_hold_expires_at' audit_deadline,
   CAST(JSON_EXTRACT(a.old_state,'$.items') AS CHAR CHARACTER SET utf8mb4) prior_items,
   CAST(JSON_EXTRACT(a.new_state,'$.items') AS CHAR CHARACTER SET utf8mb4) audit_items,
   (a.old_state->>'$.order.order_id'=CAST(o.order_id AS CHAR)
    AND a.new_state->>'$.order.order_id'=CAST(o.order_id AS CHAR)
    AND a.old_state->>'$.order.store_id'=CAST(o.store_id AS CHAR)
    AND a.new_state->>'$.order.store_id'=CAST(o.store_id AS CHAR)
    AND a.old_state->>'$.order.order_type'='product'
    AND a.new_state->>'$.order.order_type'='product'
    AND JSON_TYPE(JSON_EXTRACT(a.old_state,'$.settlements'))='ARRAY'
    AND JSON_TYPE(JSON_EXTRACT(a.new_state,'$.settlements'))='ARRAY'
    AND JSON_LENGTH(a.old_state,'$.settlements')=1 AND JSON_LENGTH(a.new_state,'$.settlements')=1
    AND a.old_state->>'$.settlements[0].settlement_id'=CAST(s.settlement_id AS CHAR)
    AND a.new_state->>'$.settlements[0].settlement_id'=CAST(s.settlement_id AS CHAR)
    AND a.old_state->>'$.settlements[0].settlement_status'='pending'
    AND a.new_state->>'$.settlements[0].settlement_status'='cancelled') audit_matches,
   EXISTS(SELECT 1 FROM payment_record p WHERE p.store_id=o.store_id AND p.order_id=o.order_id) has_payment,
   EXISTS(SELECT 1 FROM refund_record f WHERE f.store_id=o.store_id AND f.order_id=o.order_id) has_refund,
   EXISTS(SELECT 1 FROM consumption_order n
     WHERE n.store_id=o.store_id AND n.recovery_of_order_id=o.order_id) has_recovery,
   CAST(i.order_item_id AS CHAR) item_id, CAST(i.sku_id AS CHAR) sku_id, i.item_kind,
   i.requested_quantity, i.confirmed_quantity,
   CAST(r.sku_id AS CHAR) reservation_sku, r.reservation_status, r.reserved_qty,
   r.expires_at reservation_deadline, CAST(r.row_version AS CHAR) reservation_version,
   CAST(m.inventory_movement_id AS CHAR) release_id, m.on_hand_delta, m.reserved_delta, m.recorded_at released_at,
   EXISTS(SELECT 1 FROM inventory_movement sale
     WHERE sale.store_id=i.store_id AND sale.fact_type='sale' AND sale.fact_id=i.order_item_id) has_sale
 FROM consumption_order o
 JOIN order_settlement s ON s.store_id=o.store_id AND s.order_id=o.order_id
 JOIN audit_log a ON a.store_id=o.store_id AND a.object_type='consumption_order'
   AND a.object_id=CAST(o.order_id AS CHAR) AND BINARY a.object_id=BINARY CAST(o.order_id AS CHAR)
   AND a.action_key='product.expire'
 JOIN consumption_order_item i ON i.store_id=o.store_id AND i.order_id=o.order_id
 LEFT JOIN inventory_reservation r ON r.store_id=i.store_id AND r.order_id=i.order_id
   AND r.order_item_id=i.order_item_id
 LEFT JOIN inventory_movement m ON m.store_id=r.store_id AND m.sku_id=r.sku_id AND m.fact_type='release'
   AND m.fact_id=r.order_item_id AND m.fact_sequence=r.row_version
 WHERE o.store_id=CAST(? AS UNSIGNED) AND o.order_id=CAST(? AS UNSIGNED)
   AND BINARY o.order_type='product' AND BINARY o.business_scenario='normal'
   AND BINARY o.source_channel='mini_program' AND BINARY o.order_status='expired'
   AND o.customer_id IS NOT NULL AND o.recovery_of_order_id IS NULL
 ORDER BY i.order_item_id
 LIMIT 101
 """;

    private final Data db;

    ExpiredProductOriginalFacts(Data db) {
        this.db = Objects.requireNonNull(db);
    }

    record Release(String movementId, String reservationVersion, Instant recordedAt) {}

    record Line(String itemId, String skuId, int requestedQuantity, int confirmedQuantity,
                Optional<Release> releaseAtExpiry) {}

    private record Header(String version, String settlementId, Instant deadline, String auditId, Instant expiredAt) {}

    private record ItemEvidence(String skuId, int requested, int confirmed) {}

    record Snapshot(String storeId, String originalOrderId, String originalOrderVersion, String settlementId,
                    Instant holdDeadline, String expiryAuditId, Instant expiryRecordedAt, List<Line> lines) {
        Snapshot {
            lines = List.copyOf(lines);
        }
    }

    // Empty means missing, foreign-scope, already recovered, or insufficient/inconsistent original facts.
    // In particular an empty result is not a statement that there is no original trade or payment.
    Optional<Snapshot> read(String authorizedStoreId, String originalOrderId) {
        String store = Data.id(authorizedStoreId);
        String order = Data.id(originalOrderId);
        var rows = db.rows(SQL, store, order);
        if (rows.isEmpty() || rows.size() > MAX_LINES) return Optional.empty();
        var first = rows.getFirst();
        var header = header(first, store, order);
        if (header == null) return Optional.empty();
        Object priorItems = first.get("prior_items"), auditItems = first.get("audit_items");
        var expected = auditedItems(priorItems);
        if (expected == null || expected.size() != rows.size() || !expected.equals(auditedItems(auditItems)))
            return Optional.empty();

        var lines = new ArrayList<Line>();
        boolean anyExpiryRelease = false;
        for (var row : rows) {
            if (!header.equals(header(row, store, order)) || !Objects.equals(priorItems, row.get("prior_items"))
                    || !Objects.equals(auditItems, row.get("audit_items"))) return Optional.empty();
            var line = line(row, header);
            if (line == null || !new ItemEvidence(line.skuId(), line.requestedQuantity(), line.confirmedQuantity())
                    .equals(expected.remove(line.itemId()))) return Optional.empty();
            anyExpiryRelease |= line.releaseAtExpiry().isPresent();
            lines.add(line);
        }
        if (!anyExpiryRelease) return Optional.empty();
        return Optional.of(new Snapshot(store, order, header.version(), header.settlementId(), header.deadline(),
                header.auditId(), header.expiredAt(), lines));
    }

    private static Header header(Map<String, Object> row, String store, String order) {
        if (!store.equals(row.get("store_id")) || !order.equals(row.get("order_id"))
                || !"whole_order".equals(row.get("settlement_scope"))
                || !"cancelled".equals(row.get("settlement_status")) || !flag(row, "settlement_clean", true)
                || !"system".equals(row.get("actor_type")) || !"0".equals(row.get("audit_actor"))
                || !"product_hold_deadline_elapsed".equals(row.get("audit_reason"))
                || !flag(row, "audit_matches", true) || !flag(row, "has_payment", false)
                || !flag(row, "has_refund", false) || !flag(row, "has_recovery", false)) return null;
        String auditId = asId(row.get("audit_id")), settlement = asId(row.get("settlement_id"));
        String currentVersion = asId(row.get("order_version")), prior = asId(row.get("prior_version"));
        Instant deadline = utcValue(row.get("deadline")), observed = utcValue(row.get("observed_at"));
        Instant audited = utcValue(row.get("expired_recorded_at"));
        if (auditId == null || settlement == null || currentVersion == null || prior == null
                || !currentVersion.equals(row.get("audit_version"))
                || !new BigInteger(prior).add(BigInteger.ONE).toString().equals(currentVersion)
                || deadline == null || audited == null || observed == null
                || audited.isBefore(deadline) || audited.isAfter(observed)) return null;
        // ProductOrders.expire stores OrderViews.detail, not raw order_status. Data.rows serializes
        // the hold DATETIME(3) from each snapshot as a canonical UTC instant string.
        if (!"pending_settlement".equals(row.get("prior_visible_status"))
                || !"cancelled".equals(row.get("audit_visible_status"))
                || !deadline.toString().equals(row.get("prior_deadline"))
                || !deadline.toString().equals(row.get("audit_deadline"))) return null;
        return new Header(currentVersion, settlement, deadline, auditId, audited);
    }

    private static Map<String, ItemEvidence> auditedItems(Object raw) {
        if (!(raw instanceof String json)) return null;
        try {
            JsonNode items = AUDIT_ITEMS.readTree(json);
            if (!items.isArray() || items.isEmpty() || items.size() > MAX_LINES) return null;
            var evidence = new HashMap<String, ItemEvidence>();
            for (JsonNode item : items) {
                if (!item.isObject()) return null;
                String id = asId(item.path("order_item_id").textValue()), sku = asId(item.path("sku_id").textValue());
                Integer requested = auditQuantity(item.path("requested_quantity"));
                Integer confirmed = auditQuantity(item.path("confirmed_quantity"));
                if (id == null || sku == null || requested == null || requested <= 0
                        || confirmed == null || confirmed < 0 || confirmed > requested
                        || evidence.putIfAbsent(id, new ItemEvidence(sku, requested, confirmed)) != null) return null;
            }
            return evidence;
        } catch (JsonProcessingException malformed) {
            return null;
        }
    }

    private static Integer auditQuantity(JsonNode value) {
        return value.isIntegralNumber() && value.canConvertToInt() ? value.intValue() : null;
    }

    private static Line line(Map<String, Object> row, Header header) {
        String item = asId(row.get("item_id")), sku = asId(row.get("sku_id"));
        Integer requested = integer(row.get("requested_quantity")), confirmed = integer(row.get("confirmed_quantity"));
        if (item == null || sku == null || !"product".equals(row.get("item_kind"))
                || requested == null || requested <= 0 || confirmed == null || confirmed < 0 || confirmed > requested
                || !flag(row, "has_sale", false)) return null;
        if (confirmed == 0 && row.get("reservation_status") == null && row.get("reservation_version") == null
                && row.get("reservation_sku") == null && row.get("reserved_qty") == null
                && row.get("reservation_deadline") == null && row.get("release_id") == null
                && row.get("released_at") == null && row.get("on_hand_delta") == null && row.get("reserved_delta") == null)
            return new Line(item, sku, requested, 0, Optional.empty());

        String revision = asId(row.get("reservation_version")), movement = asId(row.get("release_id"));
        Integer reserved = integer(row.get("reserved_qty"));
        Instant released = utcValue(row.get("released_at"));
        if (!"released".equals(row.get("reservation_status")) || !sku.equals(row.get("reservation_sku"))
                || revision == null || "1".equals(revision) || movement == null || reserved == null || reserved <= 0
                || !Integer.valueOf(0).equals(integer(row.get("on_hand_delta")))
                || !Integer.valueOf(-reserved).equals(integer(row.get("reserved_delta")))
                || released == null || released.isAfter(header.expiredAt())) return null;
        // A zero-quantity line may retain a previously released positive hold. It is part of the original
        // order but never of the stock released by this expiry.
        if (confirmed == 0) return new Line(item, sku, requested, 0, Optional.empty());
        if (!reserved.equals(confirmed) || !header.deadline().equals(utcValue(row.get("reservation_deadline")))
                || released.isBefore(header.deadline())) return null;
        return new Line(item, sku, requested, confirmed, Optional.of(new Release(movement, revision, released)));
    }

    private static String asId(Object value) {
        if (!(value instanceof String text)) return null;
        try {
            return Data.id(text);
        } catch (Fault invalid) {
            return null;
        }
    }

    private static boolean flag(Map<String, Object> row, String key, boolean expected) {
        Object value = row.get(key);
        return value instanceof Boolean truth ? truth == expected : Integer.valueOf(expected ? 1 : 0).equals(integer(value));
    }

    private static Integer integer(Object n) {
        try {
            return switch (n) {
                case Integer value -> value;
                case Long value -> Math.toIntExact(value);
                case Short value -> value.intValue();
                case Byte value -> value.intValue();
                case BigInteger value -> value.intValueExact();
                case BigDecimal value -> value.intValueExact();
                case null, default -> null;
            };
        } catch (ArithmeticException notExact) {
            return null;
        }
    }

    private static Instant utcValue(Object raw) {
        try {
            Instant value = switch (raw) {
                case Instant instant -> instant;
                case LocalDateTime time -> time.toInstant(ZoneOffset.UTC);
                case Timestamp time -> time.toLocalDateTime().toInstant(ZoneOffset.UTC);
                case String timestamp -> Instant.parse(timestamp);
                case null, default -> null;
            };
            return value != null && value.getNano() % 1_000_000 == 0 ? value : null;
        } catch (DateTimeException invalid) {
            return null;
        }
    }
}
