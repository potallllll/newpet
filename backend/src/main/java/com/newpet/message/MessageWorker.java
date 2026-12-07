package com.newpet.message;

import com.newpet.core.Data;
import java.util.*;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

@Component
class MessageWorker {
    private static final Logger LOG = LoggerFactory.getLogger(MessageWorker.class);
    private static final int[] BACKOFF = {5, 30, 120, 300, 900, 1800, 3600};
    private static final String TYPES = String.join(",", Collections.nCopies(MessageProjection.KNOWN.size(), "?"));
    private static final Object[] EVENTS = MessageProjection.KNOWN.toArray();

    private final Data db;
    private final TransactionTemplate tx;
    private final MessageProjection projection;

    MessageWorker(Data db, PlatformTransactionManager manager, MessageProjection projection) {
        this.db = db;
        this.tx = new TransactionTemplate(manager);
        this.tx.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        this.projection = projection;
    }

    private record Lease(Object id, String token, int attempt) {}

    @Scheduled(fixedDelay = 2000)
    void dispatch() {
        var batch = tx.execute(ignored -> claim());
        if (batch == null) return;
        for (Lease lease : batch) {
            try {
                tx.executeWithoutResult(ignored -> deliver(lease));
            } catch (RuntimeException failure) {
                LOG.warn("In-app outbox event {} failed on attempt {} ({})",
                        lease.id(), lease.attempt(), failure.getClass().getSimpleName());
                tx.executeWithoutResult(ignored -> retry(lease));
            }
        }
    }

    private List<Lease> claim() {
        var rows = db.rows("""
SELECT outbox_event_id id,attempt_count FROM outbox_event
WHERE delivery_state='pending' AND next_attempt_at<=UTC_TIMESTAMP(3) AND event_type IN (%s)
ORDER BY next_attempt_at,outbox_event_id LIMIT 50 FOR UPDATE SKIP LOCKED
""".formatted(TYPES), EVENTS);
        var leases = new ArrayList<Lease>();
        for (var row : rows) {
            var token = UUID.randomUUID().toString();
            int attempt = ((Number) row.get("attempt_count")).intValue() + 1;
            db.write("""
UPDATE outbox_event SET delivery_state='leased',lease_token=UUID_TO_BIN(?),
  lease_until=UTC_TIMESTAMP(3)+INTERVAL 30 SECOND,attempt_count=?
WHERE outbox_event_id=?
""", token, attempt, row.get("id"));
            leases.add(new Lease(row.get("id"), token, attempt));
        }
        return leases;
    }

    private void deliver(Lease lease) {
        var rows = db.rows("""
SELECT outbox_event_id id,store_id,event_type,subject_id,event_payload FROM outbox_event
WHERE outbox_event_id=? AND delivery_state='leased' AND lease_token=UUID_TO_BIN(?)
  AND lease_until>UTC_TIMESTAMP(3) FOR UPDATE
""", lease.id(), lease.token());
        if (rows.isEmpty()) return;
        if (projection.project(rows.getFirst())) {
            db.write("""
UPDATE outbox_event SET delivery_state='delivered',lease_token=NULL,lease_until=NULL
WHERE outbox_event_id=? AND lease_token=UUID_TO_BIN(?)
""", lease.id(), lease.token());
        } else {
            db.write("""
UPDATE outbox_event SET delivery_state='pending',next_attempt_at=UTC_TIMESTAMP(3)+INTERVAL 5 MINUTE,
  attempt_count=GREATEST(attempt_count-1,0),lease_token=NULL,lease_until=NULL
WHERE outbox_event_id=? AND lease_token=UUID_TO_BIN(?)
""", lease.id(), lease.token());
        }
    }

    private void retry(Lease lease) {
        int delay = BACKOFF[Math.min(BACKOFF.length-1,lease.attempt()-1)];
        delay += java.util.concurrent.ThreadLocalRandom.current().nextInt(delay/5 + 1);
        db.write("""
UPDATE outbox_event SET delivery_state=?,next_attempt_at=TIMESTAMPADD(SECOND,?,UTC_TIMESTAMP(3)),
  lease_token=NULL,lease_until=NULL
WHERE outbox_event_id=? AND lease_token=UUID_TO_BIN(?) AND lease_until>UTC_TIMESTAMP(3)
""", lease.attempt() >= 8 ? "needs_review" : "pending", delay, lease.id(), lease.token());
    }

    @Scheduled(fixedDelay = 5000)
    void reclaim() {
        tx.executeWithoutResult(ignored -> db.write("""
UPDATE outbox_event SET delivery_state=IF(attempt_count>=8,'needs_review','pending'),
  lease_token=NULL,lease_until=NULL,next_attempt_at=UTC_TIMESTAMP(3)
WHERE delivery_state='leased' AND lease_until<=UTC_TIMESTAMP(3) AND event_type IN (%s)
ORDER BY lease_until,outbox_event_id LIMIT 50
""".formatted(TYPES), EVENTS));
    }
}
