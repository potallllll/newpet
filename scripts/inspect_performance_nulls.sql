-- Read-only inventory (no customer data, identities, repair, or execution permission).
-- Run only on an authorized database. This is NOT a backfill or proof of attribution.
-- Keep legitimately unassigned customer requests out of any later reconciliation.
SELECT store_id,
       CASE WHEN order_type='product' AND source_channel='mini_program'
                 AND (order_status='requested' OR (order_status='cancelled'
                       AND order_hold_expires_at IS NULL AND NOT EXISTS (
                         SELECT 1 FROM order_settlement s
                         WHERE s.store_id=o.store_id AND s.order_id=o.order_id)))
            THEN 'unconfirmed_or_terminated_product'
            ELSE 'legacy_candidate_needs_manual_review' END AS review_group,
       COUNT(*) AS order_count
FROM consumption_order o
WHERE order_performance_staff_id IS NULL
GROUP BY store_id, review_group
ORDER BY store_id, review_group;
