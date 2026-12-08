package com.newpet.wallet;

import static com.newpet.wallet.RechargeRefunds.cumulativeRecall;
import static org.junit.jupiter.api.Assertions.assertEquals;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class RechargeRefundRoundingTest {
    private BigDecimal n(String value) { return new BigDecimal(value); }

    @Test void cumulativeDifferencePreventsSplittingDrift() {
        var paid=n("100.00");
        var bonus=n("1.00");
        var first=cumulativeRecall(paid,bonus,n("33.33"),n("0.00"));
        var second=cumulativeRecall(paid,bonus,n("66.66"),first);
        var third=cumulativeRecall(paid,bonus,paid,first.add(second));
        assertEquals(n("0.33"),first);
        assertEquals(n("0.34"),second);
        assertEquals(n("0.33"),third);
        assertEquals(bonus,first.add(second).add(third));
    }

    @Test void exactHalfFenUpAndSubsequentRefundMayRecallZero() {
        assertEquals(n("0.01"),cumulativeRecall(n("2.00"),n("0.01"),n("1.00"),n("0.00")));
        assertEquals(n("0.00"),cumulativeRecall(n("2.00"),n("0.01"),n("1.01"),n("0.01")));
        assertEquals(n("0.00"),cumulativeRecall(n("2.00"),n("0.00"),n("2.00"),n("0.00")));
    }
}
