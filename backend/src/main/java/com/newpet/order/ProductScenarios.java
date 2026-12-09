package com.newpet.order;

import com.newpet.core.Data;

/** Scope for existing product operations. A snack stays a valid sale after its pet leaves.
 * V001 anchors both relationship endpoints to one store/customer. Do not lock or re-open the
 * original stay when administering a product order. No API edits this historical relationship. */
public final class ProductScenarios {
    private ProductScenarios() {}

    // o is the authorized consumption_order, never a caller-supplied alias.
    public static final String ALLOWED = """
(o.business_scenario='normal' OR (o.business_scenario='boarding_feed' AND EXISTS (
 SELECT 1 FROM boarding_product_order bp WHERE bp.store_id=o.store_id AND bp.order_id=o.order_id
  AND bp.customer_id=o.customer_id AND bp.business_scenario='boarding_feed')))
""";

    static boolean canSettle(Data db, String store, String order, Object scenario) {
        if ("normal".equals(scenario)) return true;
        if (!"boarding_feed".equals(scenario)) return false;
        return !db.rows("""
SELECT o.order_id FROM consumption_order o WHERE o.store_id=? AND o.order_id=?
 AND o.order_type='product' AND
""" + ALLOWED, store, order).isEmpty();
    }
}
