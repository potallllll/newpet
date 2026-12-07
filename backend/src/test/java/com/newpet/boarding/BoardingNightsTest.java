package com.newpet.boarding;

import static org.junit.jupiter.api.Assertions.*;

import com.newpet.core.Fault;
import java.time.Instant;
import java.time.OffsetDateTime;
import org.junit.jupiter.api.Test;

class BoardingNightsTest {
    private static Instant bj(String local) {
        return OffsetDateTime.parse(local + "+08:00").toInstant();
    }

    @Test void arrivalIsExclusiveAndDepartureIsInclusiveAtThreeInShanghai() {
        var before=bj("2028-02-29T02:59:59.999");
        var cutoff=bj("2028-02-29T03:00:00");
        var after=bj("2028-02-29T03:00:00.001");
        assertEquals(1,BoardingSupport.nights(before,cutoff));
        assertEquals(0,BoardingSupport.nights(cutoff,after));
        assertEquals(0,BoardingSupport.nights(cutoff,cutoff));
        assertEquals(2,BoardingSupport.nights(before,bj("2028-03-01T03:00:00")));
    }

    @Test void doesNotChargeForCrossingMidnightOrTwentyFourHourBlocks() {
        assertEquals(0,BoardingSupport.nights(bj("2026-12-31T23:59:00"),bj("2027-01-01T02:59:59.999")));
        assertEquals(1,BoardingSupport.nights(bj("2026-12-31T02:59:59.999"),bj("2027-01-01T02:59:59.998")));
        assertEquals(1,BoardingSupport.nights(Instant.parse("2026-12-31T18:59:59.999Z"),Instant.parse("2026-12-31T19:00:00Z")));
        assertThrows(Fault.class,()->BoardingSupport.nights(bj("2026-12-31T08:00:00"),bj("2026-12-31T07:59:59")));
    }
}
