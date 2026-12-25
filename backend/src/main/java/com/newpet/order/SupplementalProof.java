package com.newpet.order;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Secrets;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.math.BigDecimal;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.Map;
import org.springframework.stereotype.Component;

/**
 * Proof readers, not proof issuers. In this slice only disposable fixtures have the
 * trusted original materials. No request can create or amend either kind of evidence.
 */
@Component
public class SupplementalProof {
    private final Data db;

    SupplementalProof(Data db) {
        this.db = db;
    }

    public void requireSyntheticStaff(Actor a, String authorization) {
        // Sessions.require already proved the bearer is well-formed, active, bound to
        // this staff member and to the caller's effective store. Now prove its fixture origin.
        var matches = db.rows("""
                SELECT 1 FROM auth_miniapp_session s
                JOIN auth_wechat_app app ON app.appid=s.appid
                JOIN wechat_binding b ON b.appid=s.appid AND b.platform_user_id=s.platform_user_id
                WHERE s.token_digest=? AND s.platform_user_id=? AND s.store_id=? AND s.staff_id=?
                  AND s.app_audience='staff' AND app.appid='YOUR_UNIFIED_APPID'
                  AND app.open_platform_namespace='newpet-k1-local' AND app.enabled
                  AND BINARY b.openid IN ('newpet-k1-owner','newpet-m2-join','newpet-m2-join-2',
                      'newpet-m2-founder','newpet-m2-founder-2','newpet-m2-founder-3',
                      'newpet-m2-founder-4','newpet-m2-founder-5')
                FOR SHARE
                """, Secrets.digest(authorization.substring(7)),a.user(),a.store(),a.staff());
        if (matches.size()!=1) throw new Fault(403,"ACTION_FORBIDDEN");
    }

    private static boolean field(JsonNode state, String key, String expected) {
        return state.path(key).isTextual() && expected.equals(state.path(key).textValue());
    }

    private static Instant at(Map<String,Object> row,String field) {
        return Instant.parse((String)row.get(field));
    }

    private static void proven(boolean valid) {
        if (!valid) throw RefundSummaries.missingSource();
    }

    private BigDecimal fact(String store,String order,String settlement,String ref,boolean current) {
        if (ref==null || ref.isBlank()) throw RefundSummaries.missingSource();
        var found=db.rows("""
                SELECT f.verified_receivable_amount amount,f.fact_status,f.source_kind,
                       CAST(f.source_version AS CHAR) source_version,f.cause_code,
                       HEX(f.source_snapshot_digest) expected_digest,
                       SHA2(CAST(a.new_state AS CHAR CHARACTER SET utf8mb4),256) actual_digest,
                       a.new_state,s.final_receivable_amount locked_amount
                FROM settlement_receivable_fact f
                JOIN audit_log a ON a.audit_log_id=f.source_audit_id AND a.store_id=f.store_id
                  AND a.actor_type='system' AND a.action_key='c2.local_receivable_verified'
                  AND a.object_type='order_settlement' AND a.object_id=CAST(f.settlement_id AS CHAR)
                  AND a.audit_created_at<=f.verified_at
                JOIN order_settlement s ON s.store_id=f.store_id AND s.order_id=f.order_id
                  AND s.settlement_id=f.settlement_id
                WHERE f.store_id=? AND f.order_id=? AND f.settlement_id=? AND f.verified_fact_ref=?
                """+(current?"""
                  AND NOT EXISTS (SELECT 1 FROM settlement_receivable_fact n
                    WHERE n.store_id=f.store_id AND n.order_id=f.order_id AND n.settlement_id=f.settlement_id
                      AND n.supersedes_fact_id=f.fact_id)
                FOR UPDATE OF f
                """:""),store,order,settlement,ref);
        proven(found.size()==1);
        var row=found.getFirst();
        proven("verified".equals(row.get("fact_status")) &&
                "local_reconciled_order".equals(row.get("source_kind")) &&
                "recorded_receivable_too_low".equals(row.get("cause_code")) &&
                row.get("expected_digest") instanceof String digest &&
                row.get("actual_digest") instanceof String actual &&
                digest.equalsIgnoreCase(actual));
        var amount=(BigDecimal)row.get("amount");
        var locked=(BigDecimal)row.get("locked_amount");
        var source=db.decode(row.get("new_state"));
        proven(locked!=null && amount.compareTo(locked)>0 && source.isObject()
                && field(source,"order_id",order) && field(source,"settlement_id",settlement)
                && field(source,"source_version",(String)row.get("source_version"))
                && field(source,"cause_code",(String)row.get("cause_code"))
                && field(source,"locked_amount",locked.toPlainString())
                && field(source,"verified_receivable_amount",amount.toPlainString()));
        return amount;
    }

    public BigDecimal current(String store,String order,String settlement,String ref) {
        return fact(store,order,settlement,ref,true);
    }

    public BigDecimal historical(String store,String order,String settlement,String ref) {
        return fact(store,order,settlement,ref,false);
    }

    public void receipt(String store,String order,String settlement,String externalId,String method,
                        BigDecimal amount,Instant occurred,boolean lock) {
        proven(externalId!=null);
        var rows=db.rows("""
                SELECT reference_digest,verified_amount,occurred_at FROM external_collection_evidence
                WHERE store_id=? AND external_collection_id=? AND payment_method=?
                """+(lock?" FOR UPDATE":""),store,externalId,method);
        proven(rows.size()==1);
        var r=rows.getFirst();
        proven(amount.compareTo((BigDecimal)r.get("verified_amount"))==0 && occurred.equals(at(r,"occurred_at")));
        // This independent audit entry is the controlled original receipt's settlement
        // binding. The ability to name a valid cash row alone never proves that binding.
        var materials=db.rows("""
                SELECT new_state FROM audit_log WHERE store_id=? AND object_type='external_collection_evidence'
                  AND object_id=? AND actor_type='system' AND action_key='c2.local_receipt_verified'
                ORDER BY audit_log_id LIMIT 2
                """,store,externalId);
        proven(materials.size()==1 && materials.getFirst().get("new_state")!=null);
        var source=db.decode(materials.getFirst().get("new_state"));
        var initial=db.rows("""
                SELECT CAST(payment_record_id AS CHAR) id FROM payment_record
                WHERE store_id=? AND order_id=? AND settlement_id=? AND record_kind='initial_settlement'
                """,store,order,settlement);
        proven(initial.size()==1);
        String code=source.path("receipt_ref").textValue();
        // Retain the controlled reconciliation against the actual initial record.
        // An older C1 split with NULL external_collection_id is not evidence that
        // this receipt was separate from the cash already counted in that payment.
        proven(source.isObject() && code!=null && code.matches("c2-local-[a-z0-9-]{1,100}")
                && field(source,"receipt_role","verified_unbooked_supplement")
                && field(source,"initial_payment_record_id",(String)initial.getFirst().get("id"))
                && field(source,"order_id",order) && field(source,"settlement_id",settlement)
                && field(source,"payment_method",method) && field(source,"verified_amount",amount.toPlainString())
                && field(source,"occurred_at",occurred.toString())
                && MessageDigest.isEqual(Secrets.digest("newpet:c2:synthetic-receipt:"+code),
                                         (byte[])r.get("reference_digest")));
        // A fixture receipt number is global across stores and channels; refuse an
        // inconsistent import rather than guessing which shop's copied evidence to trust.
        proven(((Number)db.one("SELECT COUNT(*) n FROM external_collection_evidence WHERE reference_digest=?",
                r.get("reference_digest")).get("n")).longValue()==1);
    }
}
