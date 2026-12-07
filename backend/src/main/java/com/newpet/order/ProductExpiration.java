package com.newpet.order;

import com.newpet.core.Data;
import java.util.LinkedHashMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

/** Only the candidate scan is lock-free; every decision and closure runs under the original order lock. */
@Component
@ConditionalOnProperty(name = "newpet.product-expiration.enabled", havingValue = "true", matchIfMissing = true)
class ProductExpiration {
    private static final Logger log = LoggerFactory.getLogger(ProductExpiration.class);
    private final Data db;
    private final ProductOrders orders;
    private final TransactionTemplate transaction;

    ProductExpiration(Data db, ProductOrders orders, PlatformTransactionManager manager) {
        this.db = db;
        this.orders = orders;
        transaction = new TransactionTemplate(manager);
        transaction.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
    }

    @Scheduled(initialDelayString = "${newpet.product-expiration.initial-delay:15s}",
               fixedDelayString = "${newpet.product-expiration.fixed-delay:15s}")
    public void scan() {
        var candidates = new LinkedHashMap<String, ProductOrders.ExpiryCandidate>();
        for (var row : db.rows("""
SELECT CAST(r.store_id AS CHAR) store_id,CAST(r.order_id AS CHAR) order_id,r.expires_at,
       CAST(o.order_amount_version AS CHAR) order_amount_version
FROM inventory_reservation r FORCE INDEX(ix_reservation_due)
STRAIGHT_JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
WHERE r.reservation_status='held' AND r.expires_at IS NOT NULL AND r.expires_at<=UTC_TIMESTAMP(3)
ORDER BY r.expires_at,r.order_item_id LIMIT 100
""")) {
            String order = row.get("order_id").toString();
            candidates.putIfAbsent(order,
                    new ProductOrders.ExpiryCandidate(row.get("store_id").toString(), order,
                            row.get("order_amount_version").toString(), row.get("expires_at")));
        }
        for (var candidate : candidates.values()) {
            try {
                transaction.executeWithoutResult(ignored -> orders.expire(candidate));
            } catch (RuntimeException failure) {
                // One inconsistent order must not block the remainder, and pending facts remain retryable.
                log.warn("Product reservation expiration needs retry or review: order_id={}, failure={}",
                        candidate.order(), failure.getClass().getSimpleName());
            }
        }
    }
}
