package com.newpet.order;

import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;

class PerformanceContactTest {
    private static final String SCOPE = " WHERE o.store_id=? AND o.order_performance_staff_id=?";

    @Test
    void nationalAndPrefixedInputsBindTheSameTwoExactValues() {
        for (String mobile : List.of("19900000999", "+8619900000999")) {
            var sql = new StringBuilder(SCOPE);
            var args = new ArrayList<Object>(List.of("shop", "seller"));
            Performance.appendOfflineContact(sql, args, mobile);
            assertEquals(SCOPE + " AND c.customer_contact_mobile IN (?,?)", sql.toString());
            assertEquals(List.of("shop", "seller", "19900000999", "+8619900000999"), args);
        }
    }

    @Test
    void noAliasForLegacyShortForeignOrWildcardValues() {
        for (String mobile : List.of(" +8619900000999 ", "+86123", "+8601234567890", "+86199000009991",
                "+86+8619900000999", "8619900000999", "+14155550100", "%_", "199-0000-0999")) {
            var sql = new StringBuilder();
            var args = new ArrayList<Object>();
            Performance.appendOfflineContact(sql, args, mobile);
            assertEquals(" AND c.customer_contact_mobile=?", sql.toString());
            assertEquals(List.of(mobile), args);
        }
    }

    @Test
    void absentContactLeavesPriorPredicateAndBindingsAlone() {
        var sql = new StringBuilder(SCOPE);
        var args = new ArrayList<Object>(List.of("shop", "seller"));
        Performance.appendOfflineContact(sql, args, null);
        assertEquals(SCOPE, sql.toString());
        assertEquals(List.of("shop", "seller"), args);
    }
}
