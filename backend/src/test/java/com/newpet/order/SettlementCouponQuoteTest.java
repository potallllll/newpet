package com.newpet.order;

import static org.junit.jupiter.api.Assertions.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.Test;

class SettlementCouponQuoteTest {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final String S="{\"business_types\":[\"wash\"],\"service_item_ids\":[\"10\"]}";
    private static final String CUT="\"coupon_type\":\"direct_discount\",\"discount_amount\":\"12.00\"";
    private static BigDecimal money(String value) { return new BigDecimal(value); }

    private SettlementCouponQuote.Line line(String category,String service,String amount){
        return new SettlementCouponQuote.Line(category,service,null,amount==null?null:money(amount));
    }
    private SettlementCouponQuote.Quote q(String original,String before,String params,String scope,
            SettlementCouponQuote.Line... lines) throws Exception {
        return SettlementCouponQuote.quote(JSON.readTree("{\"coupon_name\":\"issued\",\"terms\":{\"validity_days\":30,"
                +params+",\"applicable_scope\":"+scope+"}}"),List.of(lines),money(original),money(before));
    }
    @Test void onlyMatchingLinesCountTowardBothThresholdAndDiscount() throws Exception {
        String full="\"coupon_type\":\"full_reduction\",\"minimum_spend\":\"100.00\",\"discount_amount\":\"15.00\"";
        var care=line("other","10","50.00");var differentWash=line("wash","11","10.00");
        assertNull(q("159.99","159.99",full,S,line("wash","10","99.99"),care,differentWash));
        var at=q("160.00","160.00",full,S,line("wash","10","100.00"),care,differentWash);
        assertEquals(money("100.00"),at.eligibleSubtotal());
        assertEquals(money("145.00"),at.finalReceivable());
        var largerThanEligible=q("60.00","60.00",CUT,S,line("wash","10","10.00"),care);
        assertEquals(money("10.00"),largerThanEligible.roundedDiscount());
        assertEquals(money("50.00"),largerThanEligible.finalReceivable());
    }
    @Test void exactDiscountIsSummedThenRoundedOnceHalfUp() throws Exception {
        String rate="\"coupon_type\":\"percentage_discount\",\"discount_rate\":\"0.9995\"";
        var ten=line("wash","10","10.00");var care=line("other","11","10.00");
        var single=q("20.00","20.00",rate,S,ten,care);
        assertEquals(money("0.005000"),single.exactDiscount());
        assertEquals(money("0.01"),single.roundedDiscount());
        assertEquals(money("19.99"),single.finalReceivable()); // rounding the payable instead would give 20.00
        var dual=q("30.00","30.00",rate,S,ten,care,ten);
        assertEquals(money("0.010000"),dual.exactDiscount());
        assertEquals(money("29.99"),dual.finalReceivable()); // rounding two half-fen independently would give 29.98
        var capped=q("100.00","100.00","\"coupon_type\":\"percentage_discount\",\"discount_rate\":\"0.5\",\"max_discount_amount\":\"0.01\"",S,
                line("wash","10","10.00"),line("other","11","90.00"));
        assertEquals(money("0.01"),capped.exactDiscount());
        assertEquals(money("99.99"),capped.finalReceivable());
    }
    @Test void unallocatableLegacyDifferenceOrInconsistentLineFactsFailClosed() throws Exception {
        var wash=line("wash","10","10.00");var care=line("other","11","10.00");
        assertNull(q("20.00","19.50",CUT,S,wash,care));
        assertNull(q("20.00","20.00",CUT,S,wash,line("other","11",null)));
        assertNull(q("18.00","18.00",CUT,S,wash,care));
        assertNull(q("20.00","20.00",CUT,S,wash,line(null,"11","10.00")));
        assertEquals(money("0.00"),q("10.00","8.00",CUT,S,wash).finalReceivable()); // existing full-scope reprice
    }
    @Test void malformedOrPrivateSnapshotFailsClosed() throws Exception {
        var wash=line("wash","10","100.00");
        assertNull(q("100.00","100.00",CUT+",\"coupon_note\":\"private\"",S,wash));
        assertNull(q("100.00","100.00",CUT,"{\"business_types\":[\"wash\"],\"private\":1}",wash));
        assertNull(q("100.00","100.00","\"coupon_type\":\"direct_discount\",\"discount_amount\":12.00",S,wash));
        assertNull(q("100.00","100.00","\"coupon_type\":\"percentage_discount\",\"discount_rate\":\"0.0000\"",S,wash));
    }
}
