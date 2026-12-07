package com.newpet.order;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.newpet.core.Fault;
import java.time.Instant;
import org.junit.jupiter.api.Test;

class ProductHoldRuleTest {
    private final ObjectMapper json = new ObjectMapper();
    private final Instant confirmed = Instant.parse("2026-12-01T04:00:00.345Z");

    @Test
    void capturesFiniteDeadlineOnceAtMillisecondPrecision() throws Exception {
        for (int hours : new int[]{2, 6, 12, 24, 48}) {
            var rule = json.readTree("{\"kind\":\"hours\",\"value\":" + hours + "}");
            assertEquals(confirmed.plusSeconds(hours * 3600L), ProductOrders.holdDeadline(rule, confirmed));
        }
    }

    @Test
    void neverIsExplicitAndMalformedRulesAreNotUnlimited() throws Exception {
        assertNull(ProductOrders.holdDeadline(json.readTree("{\"kind\":\"never\"}"), confirmed));
        for (String input : new String[]{"{}", "{\"kind\":\"hours\",\"value\":0}", "{\"kind\":\"never\",\"value\":12}",
                "{\"kind\":\"hours\",\"value\":25}", "{\"kind\":\"hours\",\"value\":\"24\"}", "null"}) {
            var rule = json.readTree(input);
            assertEquals(503, assertThrows(Fault.class, () -> ProductOrders.holdDeadline(rule, confirmed)).status);
        }
    }
}
