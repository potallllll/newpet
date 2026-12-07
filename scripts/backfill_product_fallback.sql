-- Select the intended NewPet database before running this one-time rollout step.
-- Run before enabling M3.1-A traffic. Safe to rerun; no existing category is
-- renamed or promoted. Store registration creates the category on new stores.
SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;

INSERT INTO product_category
    (store_id, product_category_name, product_category_sort_order, product_category_is_fallback)
SELECT s.store_id, CONVERT(0xE585B6E4BB96 USING utf8mb4), 0, TRUE
FROM store s
WHERE NOT EXISTS (
    SELECT 1 FROM product_category c
    WHERE c.fallback_guard = s.store_id
)
ORDER BY s.store_id
ON DUPLICATE KEY UPDATE product_category_id = product_category.product_category_id;

COMMIT;

SELECT COUNT(*) AS remaining_stores_missing_fallback
FROM store s
WHERE NOT EXISTS (
    SELECT 1 FROM product_category c
    WHERE c.fallback_guard = s.store_id
);