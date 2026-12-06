package com.newpet.appointment;

import static com.newpet.core.Data.*;

import com.newpet.core.Data;

import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.util.*;

@Component
@EnableScheduling
class AppointmentExpiry {
    private final Data db;

    AppointmentExpiry(Data db) {
        this.db = db;
    }

    void closePage(String store, List<Object> candidates) {
        if (candidates.isEmpty()) return;
        var args = new ArrayList<Object>();
        args.add(store);
        args.addAll(candidates);
        var due =
                db.rows(
                        "SELECT appointment_id FROM appointment WHERE store_id=? AND appointment_id"
                                + " IN ("
                                + String.join(",", Collections.nCopies(candidates.size(), "?"))
                                + ") AND appointment_status='pending' AND"
                                + " requested_start_at<=UTC_TIMESTAMP(3) ORDER BY appointment_id"
                                + " FOR UPDATE",
                        args.toArray());
        if (due.isEmpty()) return;
        args.clear();
        args.add(store);
        due.forEach(row -> args.add(row.get("appointment_id")));
        String where =
                " WHERE store_id=? AND appointment_id IN ("
                        + String.join(",", Collections.nCopies(due.size(), "?"))
                        + ")";
        db.write(
                """
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,related_request_id,audit_created_at)
SELECT store_id,'system',0,'appointment.expire','appointment',appointment_id,
  JSON_OBJECT('appointment_status','pending','appointment_version',CAST(appointment_version AS CHAR)),
  JSON_OBJECT('appointment_status','expired','appointment_version',CAST(appointment_version+1 AS CHAR)),UUID(),UTC_TIMESTAMP(3)
FROM appointment
"""
                        + where,
                args.toArray());
        db.write(
                "UPDATE appointment_revision SET revision_status='expired'"
                        + where
                        + " AND revision_status='pending'",
                args.toArray());
        db.write(
                "UPDATE appointment SET"
                        + " appointment_status='expired',appointment_version=appointment_version+1"
                        + where,
                args.toArray());
        db.write(
                """
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
SELECT store_id,CONCAT('appointment.expire:',appointment_id,':',appointment_version),'appointment.expire',appointment_id,
  JSON_OBJECT('appointment_id',CAST(appointment_id AS CHAR),'appointment_version',CAST(appointment_version AS CHAR)),UTC_TIMESTAMP(3),UTC_TIMESTAMP(3)
FROM appointment
"""
                        + where,
                args.toArray());
    }

    void restoreInitial(String store, String appt) {
        db.write(
                """
UPDATE appointment_revision SET revision_status='pending'
WHERE store_id=? AND appointment_id=? AND revision_kind='initial' AND revision_status='superseded'
ORDER BY appointment_revision_id DESC LIMIT 1
""",
                store,
                appt);
    }

    void closeExpiredChange(String store, String appt) {
        if (db.write(
                                """
UPDATE appointment_revision SET revision_status='expired' WHERE store_id=? AND appointment_id=?
  AND revision_kind='change' AND revision_status='pending' AND change_deadline_at<=UTC_TIMESTAMP(3)
""",
                                store,
                                appt)
                        == 1
                && db.one(
                                "SELECT appointment_status FROM appointment WHERE store_id=? AND"
                                    + " appointment_id=?",
                                store,
                                appt)
                        .get("appointment_status")
                        .equals("pending")) restoreInitial(store, appt);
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
        var groups = new LinkedHashMap<String, List<Object>>();
        for (var row : due)
            groups.computeIfAbsent(row.get("store_id").toString(), k -> new ArrayList<>())
                    .add(row.get("appointment_id"));
        groups.forEach(this::closePage);
        for (var row :
                db.rows(
                        """
SELECT a.store_id,a.appointment_id FROM appointment a JOIN appointment_revision r
  ON r.store_id=a.store_id AND r.appointment_id=a.appointment_id WHERE a.appointment_status IN ('pending','confirmed')
    AND r.revision_kind='change' AND r.revision_status='pending' AND r.change_deadline_at<=UTC_TIMESTAMP(3)
ORDER BY a.appointment_id LIMIT 50 FOR UPDATE OF a SKIP LOCKED
"""))
            closeExpiredChange(
                    row.get("store_id").toString(), row.get("appointment_id").toString());
    }
}
