package com.newpet.order;

import com.newpet.core.Data;
import org.slf4j.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.*;
import org.springframework.transaction.support.TransactionTemplate;

@Component
@Profile("local & !prod & !production")
@ConditionalOnProperty(name="newpet.coupon-foundation.enabled",havingValue="true")
class SettlementCouponExpiry {
    private final Data db;private final SettlementCoupons coupons;private final TransactionTemplate tx;
    private static final Logger log=LoggerFactory.getLogger(SettlementCouponExpiry.class);
    SettlementCouponExpiry(Data db,SettlementCoupons coupons,PlatformTransactionManager manager) {
        this.db=db;this.coupons=coupons;tx=new TransactionTemplate(manager);
        tx.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
    }
    @Scheduled(initialDelayString="${newpet.coupon-foundation.sweep-initial-delay:1s}",fixedDelayString="${newpet.coupon-foundation.sweep-delay:5s}")
    void scan(){
        for(var row:db.rows("""
SELECT CAST(l.store_id AS CHAR) store_id,CAST(l.order_id AS CHAR) order_id,CAST(l.settlement_id AS CHAR) settlement_id,
 HEX(l.lock_token) nonce FROM coupon_settlement_lock l WHERE l.entitlement_kind='coupon' AND l.lock_expires_at<=UTC_TIMESTAMP(3)
 AND EXISTS (SELECT 1 FROM audit_log a WHERE a.store_id=l.store_id AND a.object_type='order_settlement'
 AND a.object_id=CAST(l.settlement_id AS CHAR) AND a.action_key='settlement.coupon_lock' AND a.new_state->>'$.nonce'=HEX(l.lock_token))
 ORDER BY l.lock_expires_at,l.coupon_instance_id LIMIT 100
""")){
            try{tx.executeWithoutResult(x->coupons.expire(row.get("store_id").toString(),row.get("order_id").toString(),
                    row.get("settlement_id").toString(),row.get("nonce").toString()));}
            catch(RuntimeException ex){log.warn("Local coupon quote expiration needs review: settlement={}, failure={}",row.get("settlement_id"),ex.getClass().getSimpleName());}
        }
    }
}
