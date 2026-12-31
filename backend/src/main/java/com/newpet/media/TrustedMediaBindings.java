package com.newpet.media;

import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.util.Set;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

/** Transaction-local authority for new links only. No remote I/O or fabricated historical receipts. */
@Component
public final class TrustedMediaBindings {
    private final Data db; private final Environment env;
    public TrustedMediaBindings(Data db,Environment env){this.db=db;this.env=env;}
    public static Set<String> retained(Environment e){
        String old=e.getProperty("newpet.media.previous-approved-generations","");
        try{
            var prior=old.isEmpty()?Set.<String>of():Set.of(old.split(",",-1));
            if(prior.stream().anyMatch(x->!x.matches("clamav:g1:[a-f0-9]{64}")))throw Fault.unavailable();
            return prior;
        }catch(IllegalArgumentException invalid){throw Fault.unavailable();}
    }
    public void require(String id,String kind,String scope,String purpose,String user,String staff){
        if(!env.getProperty("newpet.media.enabled",Boolean.class,false))return;
        String generation=env.getProperty("newpet.media.scanner.manifest-sha256","");
        if(!generation.matches("[a-f0-9]{64}"))throw Fault.unavailable();
        var prior=retained(env);
        var rows=db.rows("""
          SELECT JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.scanner_policy')) policy
          FROM private_media m JOIN auth_miniapp_issuer issuer ON issuer.appid=m.upload_appid
          JOIN auth_wechat_app app ON app.appid=issuer.appid AND app.enabled
          JOIN audit_log a ON a.action_key='media.complete' AND a.object_type='private_media'
             AND BINARY a.object_id=BINARY CAST(m.private_media_id AS CHAR)
          JOIN idempotency_record i ON i.action_key=CONCAT('media.complete.',m.private_media_id)
             AND i.result_object_type='audit_log' AND BINARY i.result_object_id=BINARY CAST(a.audit_log_id AS CHAR)
             AND i.record_state='completed' AND i.result_code='OK' AND i.scope_kind=m.scope_kind AND i.scope_id=m.scope_id
          WHERE m.private_media_id=? AND m.scope_kind=? AND m.scope_id=? AND m.media_purpose=?
            AND m.uploaded_by_user_id=? AND (m.uploaded_by_staff_id <=> ?)
            AND m.media_state='verified' AND m.revoked_at IS NULL AND m.verified_at IS NOT NULL
            AND m.verified_sha256 IS NOT NULL AND BINARY m.object_version=BINARY CONCAT('v1-',LOWER(HEX(m.verified_sha256)))
            AND BINARY JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.object_version'))=m.object_version
            AND BINARY JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.media_id'))=BINARY CAST(m.private_media_id AS CHAR)
            AND NOT EXISTS(SELECT 1 FROM private_media_attachment h WHERE h.private_media_id=m.private_media_id AND h.detached_at IS NOT NULL)
            AND ((m.scope_kind='user' AND m.owner_user_id=m.scope_id AND m.uploaded_by_user_id=m.scope_id
               AND a.store_id IS NULL AND a.actor_type='customer' AND a.actor_id=m.uploaded_by_user_id
               AND i.actor_kind='customer' AND i.actor_id=a.actor_id)
             OR (m.scope_kind='store' AND m.store_id=m.scope_id AND a.store_id=m.store_id
               AND a.actor_type IN ('owner','staff') AND a.actor_id=m.uploaded_by_staff_id
               AND i.actor_kind='staff' AND i.actor_id=a.actor_id))
          FOR SHARE
          """,id,kind,scope,purpose,user,staff);
        if(rows.size()!=1||!(rows.getFirst().get("policy") instanceof String policy)
            ||!policy.equals("clamav:g1:"+generation)&&!prior.contains(policy))throw Fault.missing();
    }
}
