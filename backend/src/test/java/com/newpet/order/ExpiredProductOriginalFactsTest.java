package com.newpet.order;

import static com.newpet.core.Data.map;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.*;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.mockito.ArgumentCaptor;
import org.springframework.dao.DataAccessResourceFailureException;

class ExpiredProductOriginalFactsTest {
    private static final String STORE = "41", ORDER = "71";
    private static final Instant DEADLINE = Instant.parse("2026-12-15T00:00:00.123Z");
    private static final Instant EXPIRED_AT = DEADLINE.plusMillis(15);
    private static final Instant OBSERVED = DEADLINE.plusSeconds(90);
    private static final ObjectMapper JSON = new ObjectMapper();

    // Shape emitted by OrderViews.detail: ids are CAST AS CHAR, quantities are numeric, and
    // unrelated presentation fields are not part of the proof.
    private static Map<String, Object> auditItem(String id, String sku, Object requested, Object confirmed) {
        return map("order_item_id", id, "pet_id", null, "service_item_id", null, "sku_id", sku,
                "item_name", "synthetic product", "requested_quantity", requested, "confirmed_quantity", confirmed,
                "item_original_unit_price", "10.00", "item_original_amount", "20.00");
    }

    private static Map<String, Object> recordedItem(Map<String, Object> row) {
        return auditItem((String) row.get("item_id"), (String) row.get("sku_id"),
                row.get("requested_quantity"), row.get("confirmed_quantity"));
    }

    private static String json(Object value) {
        try {
            return JSON.writeValueAsString(value);
        } catch (JsonProcessingException invalid) {
            throw new AssertionError(invalid);
        }
    }

    private static List<Map<String, Object>> recordedItems(List<Map<String, Object>> rows,
                                                         List<Map<String, Object>> prior,
                                                         List<Map<String, Object>> after) {
        String priorJson = json(prior), auditJson = json(after);
        return rows.stream().<Map<String, Object>>map(row -> {
            var result = new LinkedHashMap<>(row);
            result.put("prior_items", priorJson);
            result.put("audit_items", auditJson);
            return result;
        }).toList();
    }
    private final Data data = mock(Data.class);
    private final ExpiredProductOriginalFacts reader = new ExpiredProductOriginalFacts(data);

    private static Map<String, Object> facts() {
        return map("store_id", STORE, "order_id", ORDER, "order_version", "7",
                "deadline", DEADLINE.toString(), "observed_at", OBSERVED, "settlement_id", "200",
                "settlement_scope", "whole_order", "settlement_status", "cancelled", "settlement_clean", true,
                "audit_id", "700", "expired_recorded_at", EXPIRED_AT, "actor_type", "system", "audit_actor", "0",
                "audit_reason", "product_hold_deadline_elapsed", "prior_version", "6", "audit_version", "7",
                "audit_matches", 1L, "prior_visible_status", "pending_settlement", "audit_visible_status", "cancelled",
                "prior_deadline", DEADLINE.toString(), "audit_deadline", DEADLINE.toString(),
                "prior_items", json(List.of(auditItem("302", "18", 4, 2))),
                "audit_items", json(List.of(auditItem("302", "18", 4, 2))),
                "has_payment", 0L, "has_refund", false, "has_recovery", false,
                "item_id", "302", "sku_id", "18", "item_kind", "product", "requested_quantity", 4L,
                "confirmed_quantity", 2, "reservation_sku", "18", "reservation_status", "released",
                "reserved_qty", 2L, "reservation_deadline", DEADLINE, "reservation_version", "4",
                "release_id", "800", "on_hand_delta", 0, "reserved_delta", -2L, "released_at", DEADLINE, "has_sale", false);
    }

    private static Map<String, Object> revised(Object... pairs) {
        var result = new LinkedHashMap<>(facts());
        result.putAll(map(pairs));
        return result;
    }

    private void supply(List<Map<String, Object>> rows) {
        when(data.rows(anyString(), eq(STORE), eq(ORDER))).thenReturn(rows);
    }

    @Test
    void originalProjectionUsesOneSameStoreReadAndPreservesOriginalVersion() {
        supply(List.of(facts()));
        var snapshot = reader.read(STORE, ORDER).orElseThrow();
        assertEquals(STORE, snapshot.storeId());
        assertEquals(ORDER, snapshot.originalOrderId());
        assertEquals("7", snapshot.originalOrderVersion());
        assertEquals("200", snapshot.settlementId());
        assertEquals(DEADLINE, snapshot.holdDeadline());
        assertEquals("700", snapshot.expiryAuditId());
        assertEquals(EXPIRED_AT, snapshot.expiryRecordedAt());
        var line = snapshot.lines().getFirst();
        assertEquals("302", line.itemId());
        assertEquals("18", line.skuId());
        assertEquals(4, line.requestedQuantity());
        assertEquals(2, line.confirmedQuantity());
        assertEquals(Optional.of(new ExpiredProductOriginalFacts.Release("800", "4", DEADLINE)), line.releaseAtExpiry());
        assertThrows(UnsupportedOperationException.class, () -> snapshot.lines().clear());

        var captured = ArgumentCaptor.forClass(String.class);
        verify(data).rows(captured.capture(), eq(STORE), eq(ORDER));
        verifyNoMoreInteractions(data);
        String sql = captured.getValue();
        assertTrue(sql.stripLeading().startsWith("SELECT "));
        assertEquals(2L, sql.chars().filter(ch -> ch == '?').count());
        assertFalse(sql.matches("(?is).*\\b(?:INSERT|DELETE|UPDATE|ALTER|FOR SHARE)\\b.*"));
        assertTrue(sql.contains("o.store_id=CAST(? AS UNSIGNED) AND o.order_id=CAST(? AS UNSIGNED)"));
        assertTrue(sql.contains("BINARY o.source_channel='mini_program'"));
        assertTrue(sql.contains("BINARY o.business_scenario='normal'"));
        assertTrue(sql.contains("BINARY o.order_status='expired'"));
        assertTrue(sql.contains("a.old_state->>'$.order.customer_visible_status' prior_visible_status"));
        assertTrue(sql.contains("a.new_state->>'$.order.customer_visible_status' audit_visible_status"));
        assertTrue(sql.contains("a.old_state->>'$.order_hold_expires_at' prior_deadline"));
        assertTrue(sql.contains("a.new_state->>'$.order_hold_expires_at' audit_deadline"));
        assertTrue(sql.contains("CAST(JSON_EXTRACT(a.old_state,'$.items') AS CHAR CHARACTER SET utf8mb4) prior_items"));
        assertTrue(sql.contains("CAST(JSON_EXTRACT(a.new_state,'$.items') AS CHAR CHARACTER SET utf8mb4) audit_items"));
        assertFalse(sql.contains("verified_fact_ref"));
        assertTrue(sql.contains("p.store_id=o.store_id AND p.order_id=o.order_id"));
        assertTrue(sql.contains("n.store_id=o.store_id AND n.recovery_of_order_id=o.order_id"));
        assertTrue(sql.contains("m.fact_id=r.order_item_id AND m.fact_sequence=r.row_version"));
        assertTrue(sql.contains("sale.store_id=i.store_id AND sale.fact_type='sale' AND sale.fact_id=i.order_item_id"));
        assertTrue(sql.contains("LIMIT 101"));
    }

    @Test
    void sameSkuOnDifferentOriginalLinesIsNotMergedAndRemovedLinesNeverReleaseAtExpiry() {
        var removedBefore = revised("item_id", "301", "confirmed_quantity", 0, "release_id", "799",
                "released_at", DEADLINE.minusSeconds(20));
        var sameSku = revised("item_id", "303", "release_id", "801", "reserved_qty", 1,
                "confirmed_quantity", 1, "reserved_delta", -1, "released_at", EXPIRED_AT);
        var neverReserved = revised("item_id", "304", "confirmed_quantity", 0, "reservation_sku", null,
                "reservation_status", null, "reserved_qty", null, "reservation_deadline", null,
                "reservation_version", null, "release_id", null, "on_hand_delta", null, "reserved_delta", null,
                "released_at", null);
        var rows = List.of(removedBefore, facts(), sameSku, neverReserved);
        var snapshotItems = rows.stream().map(ExpiredProductOriginalFactsTest::recordedItem).toList();
        supply(recordedItems(rows, snapshotItems, snapshotItems.reversed()));
        var lines = reader.read(STORE, ORDER).orElseThrow().lines();
        assertEquals(List.of("301", "302", "303", "304"),
                lines.stream().map(ExpiredProductOriginalFacts.Line::itemId).toList());
        assertEquals(List.of(Optional.empty(), Optional.of("800"), Optional.of("801"), Optional.empty()),
                lines.stream().map(line -> line.releaseAtExpiry().map(ExpiredProductOriginalFacts.Release::movementId)).toList());
        assertEquals(List.of(0, 2, 1, 0), lines.stream().map(ExpiredProductOriginalFacts.Line::confirmedQuantity).toList());
    }

    @Test
    void timestampTypesHaveTheSameExactMillisecondsAndNoBoardingCutoff() {
        supply(List.of(revised("deadline", LocalDateTime.parse("2026-12-15T00:00:00.123"),
                "reservation_deadline", Timestamp.valueOf("2026-12-15 00:00:00.123"),
                "expired_recorded_at", DEADLINE.toString())));
        var result = reader.read(STORE, ORDER).orElseThrow();
        assertEquals(DEADLINE, result.holdDeadline());
        assertEquals(DEADLINE, result.expiryRecordedAt());
    }

    @Test
    void unsignedIdsAreBoundAsCanonicalStrings() {
        String largest = "18446744073709551615";
        when(data.rows(anyString(), eq(largest), eq(ORDER))).thenReturn(List.of(revised("store_id", largest,
                "order_version", largest, "prior_version", "18446744073709551614", "audit_version", largest)));
        var result = reader.read(largest, ORDER).orElseThrow();
        assertEquals(largest, result.storeId());
        assertEquals(largest, result.originalOrderVersion());
        verify(data).rows(anyString(), eq(largest), eq(ORDER));
        verifyNoMoreInteractions(data);
    }

    @Test
    void syntacticallyInvalidIdNeverReads() {
        for (String invalid : List.of("0", "00041", "x", " 41", "18446744073709551616")) {
            assertThrows(Fault.class, () -> reader.read(invalid, ORDER));
            assertThrows(Fault.class, () -> reader.read(STORE, invalid));
        }
        verifyNoInteractions(data);
    }

    @Test
    void noMatchingCompleteRowsReturnUnsupportedAndAnOutageIsNotAnEmptyResult() {
        supply(List.of());
        assertTrue(reader.read(STORE, ORDER).isEmpty());
        when(data.rows(anyString(), eq(STORE), eq(ORDER))).thenThrow(new DataAccessResourceFailureException("test"));
        assertThrows(DataAccessResourceFailureException.class, () -> reader.read(STORE, ORDER));
    }

    @Test
    void duplicatePartialOrConflictingRowsNeverProducePartialFacts() {
        var expected = List.of(auditItem("302", "18", 4, 2), auditItem("309", "18", 4, 2));
        supply(recordedItems(List.of(facts(), facts()), expected, expected));
        assertTrue(reader.read(STORE, ORDER).isEmpty(), "ambiguous audit or settlement, same item");
        supply(recordedItems(List.of(facts(), revised("item_id", "309", "audit_id", "701")), expected, expected));
        assertTrue(reader.read(STORE, ORDER).isEmpty(), "conflicting audit roots");
        supply(recordedItems(List.of(facts(), revised("item_id", "309", "confirmed_quantity", null)), expected, expected));
        assertTrue(reader.read(STORE, ORDER).isEmpty(), "partial original");
        supply(Collections.nCopies(101, facts()));
        assertTrue(reader.read(STORE, ORDER).isEmpty(), "over bounded result");
        var removed = revised("confirmed_quantity", 0, "released_at", DEADLINE.minusSeconds(20));
        var onlyRemoved = List.of(recordedItem(removed));
        supply(recordedItems(List.of(removed), onlyRemoved, onlyRemoved));
        assertTrue(reader.read(STORE, ORDER).isEmpty(), "removed line alone is not an expiry release");
    }

    @Test
    void refusesToUseAuditOfADifferentOriginalEvenIfBothViewsAgree() {
        var row = facts();
        for (var different : List.of(
                auditItem("302", "18", 3, 2),
                auditItem("302", "18", 4, 1),
                auditItem("302", "21", 4, 2),
                auditItem("303", "18", 4, 2))) {
            supply(recordedItems(List.of(row), List.of(different), List.of(different)));
            assertTrue(reader.read(STORE, ORDER).isEmpty(), "old/new agreement does not prove the current line");
        }
    }

    @Test
    void incompleteHistoryIsNotEnoughEvenIfTheOmittedLineWasRemovedEarlier() {
        var removed = revised("item_id", "307", "confirmed_quantity", 0, "release_id", "807",
                "released_at", DEADLINE.minusSeconds(20));
        var someItems = List.of(recordedItem(facts()));
        supply(recordedItems(List.of(facts(), removed), someItems, someItems));
        assertTrue(reader.read(STORE, ORDER).isEmpty());

        var allItems = List.of(recordedItem(facts()), recordedItem(removed));
        supply(recordedItems(List.of(facts()), allItems, allItems));
        assertTrue(reader.read(STORE, ORDER).isEmpty(), "partial SELECT cannot silently drop an audited line");
    }

    @Test
    void cannotUseEvidenceThatDisagreesBetweenRowsOfTheSameRead() {
        var next = revised("item_id", "303", "release_id", "801");
        var rows = List.of(facts(), next);
        var bothItems = rows.stream().map(ExpiredProductOriginalFactsTest::recordedItem).toList();
        var projected = recordedItems(rows, bothItems, bothItems);
        projected.getLast().put("prior_items", json(List.of(recordedItem(next))));
        assertTrue(readerResult(projected).isEmpty());
    }

    private Optional<ExpiredProductOriginalFacts.Snapshot> readerResult(List<Map<String, Object>> rows) {
        supply(rows);
        return reader.read(STORE, ORDER);
    }

    @ParameterizedTest(name = "either snapshot with {0} cannot support the original")
    @MethodSource("invalidAuditItems")
    void missingMalformedOrChangedLineEvidenceIsNeverRead(String description, Object view) {
        assertTrue(readerResult(List.of(revised("prior_items", view))).isEmpty(), description);
        assertTrue(readerResult(List.of(revised("audit_items", view))).isEmpty(), description);
    }

    static Stream<Arguments> invalidAuditItems() {
        var valid = auditItem("302", "18", 4, 2);
        var missingRequested = new LinkedHashMap<>(valid);
        missingRequested.remove("requested_quantity");
        return Stream.of(
                Arguments.of("absent list", null),
                Arguments.of("JSON null list", "null"),
                Arguments.of("empty text", ""),
                Arguments.of("object instead of list", json(valid)),
                Arguments.of("empty list", "[]"),
                Arguments.of("malformed JSON", "["),
                Arguments.of("second JSON root", json(List.of(valid)) + " []"),
                Arguments.of("null row", "[null]"),
                Arguments.of("duplicate item id", json(List.of(valid, valid))),
                Arguments.of("over the original limit", json(Collections.nCopies(101, valid))),
                Arguments.of("noncanonical item id", json(List.of(auditItem("0302", "18", 4, 2)))),
                Arguments.of("other item", json(List.of(auditItem("303", "18", 4, 2)))),
                Arguments.of("other SKU", json(List.of(auditItem("302", "19", 4, 2)))),
                Arguments.of("other requested quantity", json(List.of(auditItem("302", "18", 5, 2)))),
                Arguments.of("other confirmed quantity", json(List.of(auditItem("302", "18", 4, 3)))),
                Arguments.of("missing requested quantity", json(List.of(missingRequested))),
                Arguments.of("null confirmed quantity", json(List.of(auditItem("302", "18", 4, null)))),
                Arguments.of("text as quantity", json(List.of(auditItem("302", "18", "4", 2)))),
                Arguments.of("fractional JSON number", json(List.of(auditItem("302", "18", 4, new BigDecimal("2.0"))))),
                Arguments.of("out of integer range", json(List.of(auditItem("302", "18", 2147483648L, 2)))));
    }

    @ParameterizedTest(name = "{0}={1} cannot support expired original facts")
    @MethodSource("unsupported")
    void insufficientOrContradictoryFieldsFailClosed(String field, Object value) {
        supply(List.of(revised(field, value)));
        assertTrue(reader.read(STORE, ORDER).isEmpty());
    }

    static Stream<Arguments> unsupported() {
        return Stream.of(
                Arguments.of("store_id", "42"),
                Arguments.of("order_id", "72"),
                Arguments.of("settlement_id", null),
                Arguments.of("settlement_scope", "boarding_batch"),
                Arguments.of("settlement_status", "paid"),
                Arguments.of("settlement_status", "waived"),
                Arguments.of("settlement_clean", 0),
                Arguments.of("actor_type", "staff"),
                Arguments.of("audit_actor", "3"),
                Arguments.of("audit_reason", null),
                Arguments.of("audit_matches", null),
                Arguments.of("audit_matches", false),
                Arguments.of("prior_visible_status", null),
                Arguments.of("audit_visible_status", null),
                Arguments.of("prior_visible_status", "open"),
                Arguments.of("audit_visible_status", "expired"),
                Arguments.of("prior_visible_status", "cancelled"),
                Arguments.of("audit_visible_status", "pending_settlement"),
                Arguments.of("prior_deadline", null),
                Arguments.of("audit_deadline", null),
                Arguments.of("prior_deadline", DEADLINE.minusMillis(1).toString()),
                Arguments.of("audit_deadline", DEADLINE.plusMillis(1).toString()),
                Arguments.of("prior_deadline", "2026-12-15T00:00:00.123"),
                Arguments.of("audit_deadline", "2026-12-15T00:00:00.123+08:00"),
                Arguments.of("audit_id", null),
                Arguments.of("prior_version", "5"),
                Arguments.of("audit_version", "8"),
                Arguments.of("audit_version", 7),
                Arguments.of("deadline", null),
                Arguments.of("deadline", DEADLINE.plusNanos(1)),
                Arguments.of("expired_recorded_at", DEADLINE.minusMillis(1)),
                Arguments.of("expired_recorded_at", OBSERVED.plusMillis(1)),
                Arguments.of("has_payment", 1),
                Arguments.of("has_payment", null),
                Arguments.of("has_refund", true),
                Arguments.of("has_recovery", true),
                Arguments.of("has_sale", true),
                Arguments.of("item_kind", "service"),
                Arguments.of("sku_id", "01"),
                Arguments.of("requested_quantity", 0),
                Arguments.of("confirmed_quantity", null),
                Arguments.of("confirmed_quantity", -1),
                Arguments.of("confirmed_quantity", 5),
                Arguments.of("confirmed_quantity", new BigDecimal("2.001")),
                Arguments.of("reservation_status", "held"),
                Arguments.of("reservation_status", "sold"),
                Arguments.of("reservation_sku", "24"),
                Arguments.of("reserved_qty", 3),
                Arguments.of("reservation_deadline", DEADLINE.plusMillis(1)),
                Arguments.of("reservation_version", "1"),
                Arguments.of("release_id", null),
                Arguments.of("on_hand_delta", -1),
                Arguments.of("reserved_delta", -1),
                Arguments.of("released_at", DEADLINE.minusMillis(1)),
                Arguments.of("released_at", EXPIRED_AT.plusMillis(1)));
    }
}
