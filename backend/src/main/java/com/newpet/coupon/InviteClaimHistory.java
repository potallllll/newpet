package com.newpet.coupon;

import static com.newpet.core.Data.*;
import com.newpet.core.*;
import java.util.*;
import org.springframework.stereotype.Component;

/** Existing invite/instance facts only; never use a current template to reconstruct history. */
@Component
public class InviteClaimHistory {
    private final Data db;
    public InviteClaimHistory(Data db) { this.db = db; }

    private static final String SOURCE = """
        FROM coupon_instance i JOIN invite_code v ON v.store_id=i.store_id
          AND v.invite_code_id=i.source_invite_code_id AND v.invite_code_content_type='coupon'
          AND v.coupon_template_id=i.coupon_template_id
        JOIN store_customer c ON c.store_id=i.store_id AND c.customer_id=i.customer_id
        """;
    private static final String OWN = """
        WHERE i.store_id=CAST(? AS UNSIGNED) AND i.customer_id=CAST(? AS UNSIGNED)
          AND c.platform_user_id=CAST(? AS UNSIGNED) AND c.binding_state='bound'
          AND i.coupon_source_type='invite_code' AND i.entitlement_kind='coupon'
        """;
    public static final String OWN_FROM = SOURCE + OWN;

    public Map<String, Map<String,Object>> read(String store,String customer,String user,List<String> ids) {
        if (ids.isEmpty()) return Map.of();
        var args = new ArrayList<Object>(List.of(store,customer,user));
        args.addAll(ids);
        String marks = String.join(",",Collections.nCopies(ids.size(),"CAST(? AS UNSIGNED)"));
        // Unlike legacy Coupons, this history projection treats redemption as effective only
        // after linked settlement succeeds. An anomalous non-terminal row keeps the claim,
        // derives its status from the remaining instance facts, and exposes neither order ID
        // nor redemption time. Do not rewrite legacy status, redemption, or settlement here.
        var rows = db.rows("""
            SELECT CAST(i.coupon_instance_id AS CHAR) coupon_instance_id,i.terms_snapshot,
              i.valid_from,i.valid_until,
              CASE WHEN red.order_id IS NOT NULL THEN 'used' WHEN i.removed_at IS NOT NULL THEN 'removed'
                   WHEN i.valid_until<=UTC_TIMESTAMP(3) OR i.valid_from>UTC_TIMESTAMP(3) THEN 'expired'
                   WHEN EXISTS (SELECT 1 FROM coupon_settlement_lock l WHERE l.store_id=i.store_id
                     AND l.customer_id=i.customer_id AND l.coupon_instance_id=i.coupon_instance_id
                     AND l.entitlement_kind='coupon' AND l.lock_expires_at>UTC_TIMESTAMP(3)) THEN 'locked'
                   ELSE 'available' END coupon_status,
              CAST(o.order_id AS CHAR) order_id,
              CASE WHEN o.order_id IS NOT NULL THEN red.coupon_redeemed_at END coupon_redeemed_at
            """ + SOURCE + """
            LEFT JOIN LATERAL (
              SELECT r.order_id,r.coupon_redeemed_at FROM coupon_redemption r
              JOIN order_settlement s ON s.store_id=r.store_id AND s.order_id=r.order_id
                 AND s.settlement_id=r.settlement_id AND s.settlement_status IN ('paid','waived')
              WHERE r.store_id=i.store_id AND r.customer_id=i.customer_id
                AND r.coupon_instance_id=i.coupon_instance_id AND r.entitlement_kind='coupon'
              ORDER BY r.coupon_redeemed_at DESC,r.order_id DESC,r.settlement_id DESC LIMIT 1
            ) red ON TRUE
            LEFT JOIN consumption_order o ON o.store_id=i.store_id AND o.customer_id=c.customer_id
                 AND o.order_id=red.order_id
            """ + OWN + " AND i.coupon_instance_id IN (" + marks + ")", args.toArray());

        var out = new HashMap<String,Map<String,Object>>();
        for (var row : rows) {
            var snap = db.decode(row.remove("terms_snapshot"));
            var n = snap.path("coupon_name");
            if (!n.isTextual() || n.textValue().isBlank()
                    || n.textValue().codePointCount(0,n.textValue().length())>100) throw Fault.unavailable();
            var terms = CouponTerms.publicTerms(snap);
            // A malformed stored snapshot is a dependency error, not bad customer input.
            try { CouponTerms.check(terms); } catch(Fault malformed) { throw Fault.unavailable(); }
            row.put("coupon_name",n.textValue());
            row.put("terms",terms);
            row.put("history_type","invite_claim");
            if (out.put((String)row.get("coupon_instance_id"),row) != null) throw Fault.unavailable();
        }
        return out;
    }
}
