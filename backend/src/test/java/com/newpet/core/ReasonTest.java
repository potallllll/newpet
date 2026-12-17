package com.newpet.core;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.junit.jupiter.api.Test;

import java.util.LinkedHashMap;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

class ReasonTest {
    private final ObjectNode in = new ObjectMapper().createObjectNode();

    @Test
    void emptyOptionalOrRequired() {
        for (String value : List.of("", " ", "\t\r\n", "\u3000", "\u00a0", "\u0085",
                "\u2007", "\u202f", "\ufeff", " \ufeff \u2007\u3000")) {
            in.put("reason", value);
            assertNull(Data.reason(in, "reason"));
            assertInvalid();
        }
        in.putNull("reason");
        assertNull(Data.reason(in, "reason"));
        assertInvalid();
        in.remove("reason");
        assertNull(Data.reason(in, "reason"));
        assertInvalid();
    }

    @Test
    void codePointLimitBeforeTrimAndInteriorPreservation() {
        String note = "🐾".repeat(250) + "查\u00a0明";
        in.put("reason", "\u202f" + note + "\ufeff");
        assertEquals(note, Data.requiredReason(in, "reason"));
        in.put("reason", "  " + note + "\u2007");
        assertInvalid();
        assertThrows(Fault.class, () -> Data.reason(in, "reason"));
        in.put("reason", false);
        assertInvalid();
        assertThrows(Fault.class, () -> Data.reason(in, "reason"));
    }

    @Test
    void exactLegacyProjectionPreservesDatesAndOtherFields() {
        String key = "audit_reason";
        in.put(key, " \u00a0核对\u202f ").put("timestamp", "2026-03-01T08:00:00+08:00");
        var normalized = in.deepCopy().put(key, Data.reason(in, key)).put("timestamp", "2026-03-01T00:00:00Z");
        var posted = Writes.CanonicalRequest.withReason(normalized, in, key).canonicalOnly();
        assertNull(posted.original());
        assertEquals(normalized.deepCopy().put(key, "\u00a0核对\u202f"), posted.previous());
        assertEquals("核对", normalized.get(key).textValue());
        var byName = Writes.CanonicalRequest.withAudit(
                Data.map("version", "1", "target", "23", "reason", "核对"), in, "reason");
        assertSame(in, byName.original());
        LinkedHashMap<?, ?> old = assertInstanceOf(LinkedHashMap.class, byName.previous());
        assertEquals(List.of("version", "target", "reason"), List.copyOf(old.keySet()));
        assertEquals("\u00a0核对\u202f", old.get("reason"));
        assertNull(Writes.CanonicalRequest.withReason(normalized, in.put(key, " 核对 "), key).previous());
    }

    @Test
    void requiredTextIsNotSilentlyRewritten() {
        for (String value : List.of("", "\t", "\u00a0", "\u2007", "\u202f", "\ufeff", " \u3000\u00a0")) {
            in.put("value", value);
            assertEquals(400, assertThrows(Fault.class, () -> Data.text(in, "value", 8)).status);
        }
        String original = "\u00a0提 示\ufeff";
        assertEquals(original, Data.text(in.put("value", original), "value", 5));
    }

    private void assertInvalid() {
        var error = assertThrows(Fault.class, () -> Data.requiredReason(in, "reason"));
        assertEquals(400, error.status);
        assertEquals("INVALID_REQUEST", error.code);
    }
}
