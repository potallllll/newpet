package com.newpet.appointment;

import static org.junit.jupiter.api.Assertions.*;

import com.newpet.core.Fault;

import org.junit.jupiter.api.Test;

import java.time.Instant;

class AppointmentWindowTest {
    @Test
    void earlierOfBothStartTimesClosesAtSixHoursExactly() {
        var older = Instant.parse("2026-12-10T09:00:00Z");
        var earlierProposal = Instant.parse("2026-12-10T08:00:00Z");
        var cutoff = AppointmentActions.deadline(older, earlierProposal);
        assertEquals(Instant.parse("2026-12-10T02:00:00Z"), cutoff);
        assertEquals(cutoff, AppointmentActions.deadline(earlierProposal, older));
        assertDoesNotThrow(
                () -> AppointmentActions.requireBeforeDeadline(cutoff.minusMillis(1), cutoff));
        var rejected =
                assertThrows(
                        Fault.class,
                        () -> AppointmentActions.requireBeforeDeadline(cutoff, cutoff));
        assertEquals(422, rejected.status);
        assertEquals("TIME_WINDOW_CLOSED", rejected.code);
    }
}
