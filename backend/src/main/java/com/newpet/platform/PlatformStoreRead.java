package com.newpet.platform;

import static com.newpet.core.Data.map;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import java.time.Instant;
import java.util.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** M7 candidate: reads the current effective SQL store row only, never infers historical review. */
@Service
@ConditionalOnProperty(name = "newpet.platform.web.enabled", havingValue = "true")
public class PlatformStoreRead {
    private final Data db;
    private final Pages pages;
    private final PlatformAdminAuth auth;
    PlatformStoreRead(Data db, Pages pages, PlatformAdminAuth auth) {
        this.db = db;
        this.pages = pages;
        this.auth = auth;
        // Fail startup when this explicitly enabled module lacks current-store projection columns.
        db.rows("""
            SELECT store_id,store_name,store_address,store_status,store_profile_version,
                   store_profile_activated_at,created_at,store_front_photo_ref,store_business_license_ref
            FROM store LIMIT 0
            """);
    }

    private static final String BASE = """
        SELECT CAST(store_id AS CHAR) store_id,store_name,store_address,store_status,
            CAST(store_profile_version AS CHAR) store_profile_version,
            DATE_FORMAT(store_profile_activated_at,'%Y-%m-%dT%H:%i:%s.%fZ') store_profile_activated_at,
            DATE_FORMAT(created_at,'%Y-%m-%dT%H:%i:%s.%fZ') created_at
        FROM store
        """;
    static final Map<String,Object> REVIEW = Collections.unmodifiableMap(map(
        "source","not_connected","pending_count",null
    ));

    @Transactional
    public Map<String,Object> list(String token, String query, String status, String cursor, Integer limit) {
        // The session and the read share one transaction; auth keeps its existing lock and session rules.
        String adminId = auth.session(token).get("platform_admin_id").toString();
        String q = query == null ? "" : query.strip();
        if (q.codePointCount(0,q.length()) > 100) throw Fault.bad();
        String state = status == null ? "" : status;
        if (!Set.of("","active","deactivated").contains(state)) throw Fault.bad();
        int size = pages.size(limit);
        String scope = "m7-store-read:" + adminId + ":" + state + ":" + q;
        List<Object> parameters = new ArrayList<>(List.of(q,q,q,state,state));
        String where = """
            WHERE (?='' OR LOCATE(?,store_name)>0 OR CAST(store_id AS CHAR)=?)
              AND (?='' OR store_status=?)
            """;
        if (cursor != null) {
            String position = pages.verifiedPosition(cursor,scope);
            String[] parts = position.split("\\|",-1);
            if (parts.length != 2) throw Fault.bad();
            Instant at = Data.instant(parts[0]);
            String id = Data.id(parts[1]);
            where += " AND (created_at<? OR (created_at=? AND store_id<?)) ";
            parameters.add(Data.utc(at));
            parameters.add(Data.utc(at));
            parameters.add(id);
        }
        parameters.add(size+1);
        var rows = db.rows(BASE + where + " ORDER BY created_at DESC,store_id DESC LIMIT ?",parameters.toArray());
        String next = null;
        if (rows.size() > size) {
            rows = new ArrayList<>(rows.subList(0,size));
            var last = rows.getLast();
            next = pages.cursor(last.get("created_at")+"|"+last.get("store_id"),scope);
        }
        rows.forEach(PlatformStoreRead::markReview);
        return map("items",rows,"next_cursor",next,"review_queue",REVIEW);
    }

    @Transactional
    public Map<String,Object> detail(String token,String storeId) {
        auth.session(token);
        String id = Data.id(storeId);
        // Ref presence is not proof of file availability/validity; never expose raw media handles.
        var row = db.one("""
            SELECT CAST(store_id AS CHAR) store_id,store_name,store_address,store_status,
              CAST(store_profile_version AS CHAR) store_profile_version,
              DATE_FORMAT(store_profile_activated_at,'%Y-%m-%dT%H:%i:%s.%fZ') store_profile_activated_at,
              DATE_FORMAT(created_at,'%Y-%m-%dT%H:%i:%s.%fZ') created_at,
              store_front_photo_ref IS NOT NULL AS front_ref_recorded,
              store_business_license_ref IS NOT NULL AS license_ref_recorded
            FROM store WHERE store_id=?
            """,id);
        // MySQL expression values may be returned as numeric or Boolean; normalize explicit booleans.
        row.put("front_ref_recorded",bool(row.get("front_ref_recorded")));
        row.put("license_ref_recorded",bool(row.get("license_ref_recorded")));
        markReview(row);
        row.put("media_access","not_connected");
        return row;
    }
    private static boolean bool(Object value) {
        return value instanceof Boolean b ? b : value instanceof Number n && n.intValue()!=0;
    }
    private static void markReview(Map<String,Object> row) {
        row.put("review_status",null);
        row.put("review_source","not_connected");
    }
}
