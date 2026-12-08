package com.newpet.order;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.List;
import java.util.Set;

/** A quote uses immutable coupon terms and authoritative original line amounts, never a client price. */
final class SettlementCouponQuote {
    record Line(String category, String service, String sku, BigDecimal originalAmount) {}
    record Quote(BigDecimal eligibleSubtotal, BigDecimal exactDiscount,
                 BigDecimal roundedDiscount, BigDecimal finalReceivable) {}
    private static final Set<String> CATEGORIES=Set.of("wash","groom","other","boarding","product");
    private static final Set<String> PUBLIC_TERMS=Set.of("coupon_type","discount_amount","discount_rate",
            "minimum_spend","max_discount_amount","applicable_scope","validity_days");
    private static final Set<String> SCOPE_FIELDS=Set.of("business_types","service_item_ids","sku_ids");
    private SettlementCouponQuote() {}

    static Quote quote(JsonNode snapshot, List<Line> lines, BigDecimal original, BigDecimal beforeSelection) {
        if (snapshot==null || !snapshot.isObject() || !snapshot.path("coupon_name").isTextual()
                || snapshot.path("coupon_name").asText().isBlank() || lines.isEmpty()
                || original==null || beforeSelection==null) return null;
        var t=snapshot.path("terms");
        if(!t.isObject()) return null;
        for(var it=t.fieldNames();it.hasNext();) if(!PUBLIC_TERMS.contains(it.next())) return null;
        var scope=t.path("applicable_scope");
        if(!scope.isObject() || !scope.path("business_types").isArray()) return null;
        for(var it=scope.fieldNames();it.hasNext();) if(!SCOPE_FIELDS.contains(it.next())) return null;
        if(!strings(scope.path("business_types")) || (scope.has("service_item_ids") && !strings(scope.get("service_item_ids")))
                || (scope.has("sku_ids") && !strings(scope.get("sku_ids")))) return null;
        try {
            BigDecimal total=BigDecimal.ZERO, eligible=BigDecimal.ZERO;
            boolean hasEligible=false, hasIneligible=false;
            for(var line:lines) {
                if(line.category()==null || !CATEGORIES.contains(line.category()) || line.originalAmount()==null
                        || line.originalAmount().signum()<0 || ("product".equals(line.category()) != (line.sku()!=null))) return null;
                var amount=line.originalAmount().setScale(2,RoundingMode.UNNECESSARY);
                total=total.add(amount);
                if(matches(scope,line)) {
                    hasEligible=true;
                    eligible=eligible.add(amount);
                } else {
                    hasIneligible=true;
                }
            }
            // Canceled lines or legacy prices can leave an original balance that does not
            // reconcile. An order-wide override has no per-line authority for a partial coupon.
            if(!hasEligible || total.compareTo(original)!=0
                    || (hasIneligible && beforeSelection.compareTo(original)!=0)) return null;
            BigDecimal threshold=t.has("minimum_spend") ? decimal(t,"minimum_spend") : BigDecimal.ZERO;
            if(eligible.compareTo(threshold)<0) return null;
            BigDecimal discount;
            switch(t.path("coupon_type").asText("")) {
                case "full_reduction","direct_discount" -> {
                    if(t.has("discount_rate") || t.has("max_discount_amount")
                            || ("full_reduction".equals(t.get("coupon_type").asText()) && threshold.signum()<=0)) return null;
                    discount=decimal(t,"discount_amount");
                    if(discount.signum()<=0) return null;
                }
                case "percentage_discount" -> {
                    var rateField=t.path("discount_rate");
                    if(t.has("discount_amount") || !rateField.isTextual() || !rateField.asText().matches("0\\.[0-9]{1,4}")) return null;
                    var rate=new BigDecimal(rateField.asText());
                    if(rate.signum()<=0 || rate.compareTo(BigDecimal.ONE)>=0) return null;
                    // Multiplying the sum is algebraically identical to summing all exact
                    // line discounts; never round individual line discounts or the payable amount.
                    discount=eligible.multiply(BigDecimal.ONE.subtract(rate));
                    if(t.has("max_discount_amount")) {
                        var cap=decimal(t,"max_discount_amount");
                        if(cap.signum()<=0) return null;
                        discount=discount.min(cap);
                    }
                }
                default -> { return null; }
            }
            BigDecimal exact=discount.min(eligible);
            BigDecimal rounded=exact.setScale(2,RoundingMode.HALF_UP);
            return new Quote(eligible,exact,rounded,original.subtract(rounded).setScale(2,RoundingMode.UNNECESSARY));
        } catch (IllegalArgumentException | ArithmeticException malformed) {
            return null;
        }
    }
    private static boolean matches(JsonNode scope,Line line) {
        if(!contains(scope.path("business_types"),line.category())) return false;
        if("boarding".equals(line.category())) return true;
        var ids=line.sku()!=null ? scope.path("sku_ids") : scope.path("service_item_ids");
        return ids.size()==0 || contains(ids,line.sku()!=null ? line.sku() : line.service());
    }
    private static boolean strings(JsonNode a) {
        if(!a.isArray()) return false;
        for(var x:a) if(!x.isTextual()) return false;
        return true;
    }
    private static boolean contains(JsonNode a,String v) {
        if(v!=null) for(var x:a) if(v.equals(x.textValue())) return true;
        return false;
    }
    private static BigDecimal decimal(JsonNode t,String field) {
        var value=t.path(field);
        if(!value.isTextual() || !value.asText().matches("(0|[1-9][0-9]{0,16})\\.[0-9]{2}")) throw new IllegalArgumentException();
        return new BigDecimal(value.asText());
    }
}
