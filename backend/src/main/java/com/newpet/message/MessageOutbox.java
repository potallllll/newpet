package com.newpet.message;

import static com.newpet.core.Data.map;

import com.newpet.core.Data;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.ThreadLocalRandom;

/** One local in-app projection; no network call, WeChat delivery, or business-state mutation. */
@Component
public class MessageOutbox {
    private static final Logger log = LoggerFactory.getLogger(MessageOutbox.class);
    private final NoticeCatalog catalog;
    private final String ours;
    private static final String TOKEN_VALID =
            " WHERE outbox_event_id=? AND delivery_state='leased' AND lease_token=? AND lease_until>UTC_TIMESTAMP(3)";
    private static final int[] BACKOFF_SECONDS = {5, 30, 120, 300, 900, 1800, 3600};

    private final Data db;
    private final TransactionTemplate tx;
    private final SecureRandom random = new SecureRandom();

    MessageOutbox(Data db, PlatformTransactionManager transactions, NoticeCatalog catalog) {
        this.db = db;
        this.catalog=catalog;
        this.ours=" AND e.event_type IN ("+catalog.eventNames(null)+")"
                +" AND NOT EXISTS (SELECT 1 FROM outbox_channel_delivery d WHERE d.outbox_event_id=e.outbox_event_id)";
        this.tx = new TransactionTemplate(transactions);
        this.tx.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        this.tx.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        this.tx.setTimeout(10);
    }

    record Lease(String id, byte[] token) {}
    private static final class ExpiredLease extends RuntimeException {}

    @Scheduled(fixedDelay = 2000)
    public void distribute() {
        // One worker, one in-flight event: do not hold up to 50 stale leases while processing a backlog.
        for (int i = 0; i < 50; i++) {
            var lease = tx.execute(status -> claim());
            if (lease == null) return;
            try {
                tx.executeWithoutResult(status -> project(lease));
            } catch (ExpiredLease ignored) {
                // Roll back this projection; a newer lease (or the stale-lease sweep) owns it now.
            } catch (RuntimeException failure) {
                log.warn("In-app event {} could not be projected ({})", lease.id(), failure.getClass().getSimpleName());
                tx.executeWithoutResult(status -> retry(lease));
            }
        }
    }

    private Lease claim() {
        var rows = db.rows("""
                SELECT CAST(e.outbox_event_id AS CHAR) id FROM outbox_event e FORCE INDEX(ix_outbox_due)
                 WHERE e.delivery_state='pending' AND e.next_attempt_at<=UTC_TIMESTAMP(3)
                """ + ours + " ORDER BY e.next_attempt_at,e.outbox_event_id LIMIT 1 FOR UPDATE OF e SKIP LOCKED");
        if (rows.isEmpty()) return null;
        String id = rows.getFirst().get("id").toString();
        byte[] token = new byte[16];
        random.nextBytes(token);
        db.write("""
                UPDATE outbox_event SET delivery_state='leased',lease_token=?,
                  lease_until=DATE_ADD(UTC_TIMESTAMP(3), INTERVAL 30 SECOND),attempt_count=attempt_count+1
                WHERE outbox_event_id=?
                """, token, id);
        return new Lease(id, token);
    }

    private void project(Lease lease) {
        var events = db.rows("SELECT CAST(store_id AS CHAR) store_id,event_type,event_payload FROM outbox_event"
                + TOKEN_VALID + " FOR UPDATE", lease.id(), lease.token());
        if (events.isEmpty()) return;
        var event = events.getFirst();
        String type = event.get("event_type").toString();
        var notice = catalog.notice(type);
        // Never reassign a materialized event to another account even after a later change of binding.
        if (!db.rows("SELECT message_id FROM in_app_message WHERE outbox_event_id=? AND message_type=? LIMIT 1 FOR SHARE",
                lease.id(), type).isEmpty()) {
            finish(lease);
            return;
        }
        // Customer creation and cart/order writes lock platform_user before store_customer.
        // Use that order for every source, not just boarding check-in. The identity hint
        // may change before the authoritative locking recheck; never trust it alone.
        var identity = db.rows(notice.source().lockRecipientSql(), lease.id()).stream().findFirst().orElse(Map.of());
        if (notice.source() == NoticeCatalog.Source.RECHARGE) {
            // Wallet writes consistently lock customer -> wallet. The projection must
            // not hold a wallet/ledger row while waiting for that same customer.
            db.rows(notice.source().lockWalletCustomerSql(), lease.id());
        }
        var facts = db.rows(notice.source().factSql(), lease.id());
        if (facts.isEmpty()) {
            // No authorized underlying fact (e.g. internal care carrying a forged notify flag).
            // Do not create even a title, count, thumbnail or jump target.
            finish(lease);
            return;
        }
        var fact = facts.getFirst();
        var recipient = fact.get("recipient");
        if (recipient != null && !recipient.equals(identity.get("user_id"))) {
            // The binding changed before the locking reread. Reconsider the original event
            // later; acquiring a second identity here would reverse the lock order again.
            waitForBinding(lease, true);
            return;
        }
        if ("appointment.create".equals(type))
            projectStaffAppointment(lease, event.get("store_id").toString(), fact.get("target_id"));
        if (recipient == null || !"active".equals(identity.get("account_status"))) {
            // No safe binding yet. Keep the original outbox identity for later binding, never use
            // a phone lookup. Waiting for an identity is not a failed delivery.
            waitForBinding(lease, false);
            return;
        }
        String store = event.get("store_id").toString();
        String priority = "boarding.care".equals(type)
                && db.decode(event.get("event_payload")).path("important").asBoolean() ? "important" : notice.priority();
        var visible = map("message_title", notice.title(), "message_summary",
                notice.summary(fact.get("credited"), fact.get("balance_after"), fact.get("original_gift_count")),
                "jump_target", notice.source().target(store, fact.get("target_id")));
        db.write("""
                INSERT INTO in_app_message(outbox_event_id,store_id,recipient_user_id,message_type,
                  message_priority,visible_payload,created_at)
                SELECT e.outbox_event_id,e.store_id,?,?,?, ?,e.created_at FROM outbox_event e WHERE e.outbox_event_id=?
                ON DUPLICATE KEY UPDATE message_id=in_app_message.message_id
                """, recipient, type, priority, db.encode(visible), lease.id());
        finish(lease);
    }

    private void projectStaffAppointment(Lease lease, String store, Object appointment) {
        var notice = NoticeCatalog.STAFF_APPOINTMENT;
        var visible = map("message_title", notice.title(), "message_summary", notice.summary(),
                "jump_target", notice.source().target(store, appointment));
        db.write("""
                INSERT INTO in_app_message(outbox_event_id,store_id,recipient_user_id,message_type,
                  message_priority,visible_payload,created_at)
                SELECT e.outbox_event_id,e.store_id,s.platform_user_id,?,?,?,e.created_at
                FROM outbox_event e JOIN staff s ON s.store_id=e.store_id AND s.staff_status='active'
                JOIN store t ON t.store_id=e.store_id AND t.store_status='active'
                WHERE e.outbox_event_id=?
                ON DUPLICATE KEY UPDATE message_id=in_app_message.message_id
                """, NoticeCatalog.STAFF_APPOINTMENT_TYPE, notice.priority(), db.encode(visible), lease.id());
    }

    private void waitForBinding(Lease lease, boolean changed) {
        String delay = changed ? "2 SECOND" : "1 HOUR";
        guarded("UPDATE outbox_event SET delivery_state='pending',lease_token=NULL,lease_until=NULL,"
                + "attempt_count=attempt_count-1,next_attempt_at=DATE_ADD(UTC_TIMESTAMP(3), INTERVAL " + delay + ")",
                lease);
    }

    private void finish(Lease lease) {
        guarded("UPDATE outbox_event SET delivery_state='delivered',lease_token=NULL,lease_until=NULL", lease);
    }

    private void guarded(String update, Lease lease) {
        if (db.write(update + TOKEN_VALID, lease.id(), lease.token()) != 1) throw new ExpiredLease();
    }

    private void retry(Lease lease) {
        var rows = db.rows("SELECT attempt_count FROM outbox_event" + TOKEN_VALID + " FOR UPDATE",
                lease.id(), lease.token());
        if (rows.isEmpty()) return;
        int attempts = ((Number) rows.getFirst().get("attempt_count")).intValue();
        reschedule(lease.id(), attempts);
    }

    private void reschedule(String id, int attempts) {
        boolean review = attempts >= 8;
        int base = BACKOFF_SECONDS[Math.clamp(attempts - 1, 0, BACKOFF_SECONDS.length - 1)];
        int delay = base + ThreadLocalRandom.current().nextInt(1 + base / 5);
        db.write("""
                UPDATE outbox_event SET delivery_state=?,next_attempt_at=TIMESTAMPADD(SECOND,?,UTC_TIMESTAMP(3)),
                  lease_token=NULL,lease_until=NULL WHERE outbox_event_id=?
                """, review ? "needs_review" : "pending", delay, id);
        if (review) log.error("In-app outbox event {} reached its retry budget; manual review required", id);
    }

    @Scheduled(fixedDelay = 5000)
    public void recoverExpired() {
        tx.executeWithoutResult(status -> {
            var expired = db.rows("""
                    SELECT CAST(e.outbox_event_id AS CHAR) id,e.attempt_count FROM outbox_event e FORCE INDEX(ix_outbox_stale_lease)
                    WHERE e.delivery_state='leased' AND e.lease_until<=UTC_TIMESTAMP(3)
                    """ + ours + " ORDER BY e.lease_until,e.outbox_event_id LIMIT 50 FOR UPDATE OF e SKIP LOCKED");
            for (var row : expired) reschedule(row.get("id").toString(), ((Number) row.get("attempt_count")).intValue());
        });
    }
}
