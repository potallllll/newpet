package com.newpet.catalog;

import static com.newpet.core.Data.instant;

import com.fasterxml.jackson.databind.JsonNode;

import java.time.Instant;
import java.time.LocalTime;
import java.time.ZoneId;

public final class BusinessHours {
    public static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");

    private BusinessHours() {}

    public static boolean isOpen(JsonNode hours, JsonNode closures, Instant start) {
        for (var closure : closures) {
            if (!start.isBefore(instant(closure.path("starts_at").asText()))
                    && start.isBefore(instant(closure.path("ends_at").asText()))) return false;
        }
        var local = start.atZone(ZONE);
        LocalTime time = local.toLocalTime();
        for (var window : hours) {
            if (window.path("weekday").asInt() == local.getDayOfWeek().getValue()
                    && !time.isBefore(LocalTime.parse(window.path("local_start").asText()))
                    && time.isBefore(LocalTime.parse(window.path("local_end").asText())))
                return true;
        }
        return false;
    }
}
