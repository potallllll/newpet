package com.newpet.appointment;

import static com.newpet.core.Data.*;

import com.newpet.core.Data;
import com.newpet.core.Writes;

import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.util.*;

@Component
@EnableScheduling
class AppointmentExpiry {
    private final Data db;
    private final Writes writes;

    AppointmentExpiry(Data db, Writes writes) {
        this.db = db;
        this.writes = writes;
    }

    // Called inside the caller's transaction. Recheck the deadline under the same lock as
    // confirmation.
    boolean close(String store, String appointment, String request) {
        var rows =
                db.rows(
                        """
SELECT appointment_version FROM appointment WHERE store_id=? AND appointment_id=? AND appointment_status='pending'
    AND requested_start_at<=UTC_TIMESTAMP(3) FOR UPDATE
""",
                        store,
                        appointment);
        if (rows.isEmpty()) return false;
        String previous = rows.getFirst().get("appointment_version").toString();
        String version =
                new java.math.BigInteger(previous).add(java.math.BigInteger.ONE).toString();
        db.write(
                """
UPDATE appointment_revision SET revision_status='expired' WHERE store_id=? AND appointment_id=? AND revision_status='pending'
""",
                store,
                appointment);
        db.write(
                "UPDATE appointment SET"
                        + " appointment_status='expired',appointment_version=appointment_version+1"
                        + " WHERE store_id=? AND appointment_id=?",
                store,
                appointment);
        db.write(
                """
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,
    related_request_id,audit_created_at) VALUES(?,'system',0,'appointment.expire','appointment',?,?,?,?,UTC_TIMESTAMP(3))
""",
                store,
                appointment,
                db.encode(map("appointment_status", "pending", "appointment_version", previous)),
                db.encode(map("appointment_status", "expired", "appointment_version", version)),
                request);
        writes.event(store, "appointment.expire", appointment, version);
        return true;
    }

    @Scheduled(fixedDelay = 30000)
    @Transactional
    public void reap() {
        var due =
                db.rows(
                        """
SELECT store_id,appointment_id FROM appointment WHERE appointment_status='pending'
    AND requested_start_at<=UTC_TIMESTAMP(3) ORDER BY store_id,appointment_id LIMIT 50
""");
        for (var row : due)
            close(
                    row.get("store_id").toString(),
                    row.get("appointment_id").toString(),
                    UUID.randomUUID().toString());
    }
}
