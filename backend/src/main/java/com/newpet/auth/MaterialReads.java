package com.newpet.auth;

import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.media.MediaIntentInput.Purpose;
import com.newpet.media.localpilot.PrivateFilesystemStore.*;
import com.newpet.media.localpilot.PrivateMediaGateway;
import com.newpet.media.localpilot.PrivateMediaGateway.*;

import jakarta.servlet.http.*;
import org.springframework.context.annotation.Profile;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;

import org.springframework.http.*;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;
import java.time.*;
import java.util.*;
import static com.newpet.auth.SqlMediaAuthority.str;

/** Owner-only current or never-bound prepared material. The HTTP caller cannot select a store.
 * Each gateway recheck resolves a new consistent SQL snapshot; no transaction spans reading file bytes. */
abstract class MaterialReads implements Authority {
    final MediaHttpEndpoints http; private final TransactionTemplate lookup;
    MaterialReads(MediaHttpEndpoints h,PlatformTransactionManager tm){
        http=h;
        lookup=new TransactionTemplate(tm);lookup.setReadOnly(true);
        lookup.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        lookup.setIsolationLevel(TransactionDefinition.ISOLATION_REPEATABLE_READ);
    }
    public Optional<UploadPermit> pendingUpload(MiniSession s,String id){return Optional.empty();}
    public Optional<DownloadPermit> currentDownload(MiniSession s,String id){return Optional.empty();}
    public Optional<MaterialPermit> currentMaterial(Session ref,MaterialTarget target,String id){
        return lookup.execute(st->resolve(ref,target,id));
    }
    record Reviewed(String store,Principal actor){}
    Optional<Reviewed> reviewStore(Session ref,MaterialTarget target){return Optional.empty();}
    boolean readAllowed(){return true;}
    void markReview(ResponseEntity.BodyBuilder b,MaterialTarget t){}
    private Optional<MaterialPermit> resolve(Session ref,MaterialTarget t,String mid){
        Data.id(mid);
        if(!readAllowed())throw Fault.unavailable();
        if(!SqlMediaAuthority.doc(t.purpose()))return Optional.empty();
        if(t.view()==View.OWNER_PREPARED && t.snapshot()==Snapshot.PREPARED && ref instanceof MiniSession mini){
            var actor=http.bridge().principal(mini,false,false).orElse(null);
            return actor instanceof Member m && "merchant_owner".equals(m.role())?prepared(m,t,mid):Optional.empty();
        }
        if(t.snapshot()!=Snapshot.CURRENT)return Optional.empty();
        String store; Principal actor;
        if(ref instanceof MiniSession mini && t.view()==View.OWNER_CURRENT){
            var actual=http.bridge().principal(mini,false,false).orElse(null);
            if(!(actual instanceof Member m) || !"merchant_owner".equals(m.role()))return Optional.empty();
            store=m.storeId();actor=m;
        }else{
            var reviewed=reviewStore(ref,t);if(reviewed.isEmpty())return Optional.empty();
            store=reviewed.get().store();actor=reviewed.get().actor();
        }
        String purpose=SqlMediaAuthority.name(t.purpose());
        var rows=http.bridge().db.rows("""
          SELECT CAST(o.store_profile_version AS CHAR) revision,CAST(att.media_attachment_id AS CHAR) attachment,
                 CONVERT(m.object_key USING ascii) objkey, CONVERT(m.object_version USING ascii) ver,
                 LOWER(HEX(m.verified_sha256)) sha,m.declared_mime,m.declared_size,
                 JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.scanner_policy')) scanner,
                 JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.width')) width,
                 JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.height')) height
          FROM store o JOIN private_media m ON m.store_id=o.store_id AND m.scope_kind='store' AND m.scope_id=o.store_id
          JOIN private_media_attachment att ON att.private_media_id=m.private_media_id AND att.scope_kind=m.scope_kind
                AND att.scope_id=m.scope_id AND att.media_purpose=m.media_purpose AND att.resource_kind='store'
                AND att.resource_id=o.store_id AND att.resource_slot=m.media_purpose AND att.detached_at IS NULL
          JOIN audit_log a ON a.action_key='media.complete' AND a.object_type='private_media'
                AND BINARY a.object_id=BINARY CAST(m.private_media_id AS CHAR)
                AND ((a.store_id IS NULL AND a.actor_type='customer' AND a.actor_id=m.uploaded_by_user_id)
                  OR (a.store_id=o.store_id AND a.actor_type='owner' AND a.actor_id=m.uploaded_by_staff_id))
          JOIN idempotency_record i ON i.result_object_type='audit_log' AND i.result_code='OK' AND i.record_state='completed'
                AND i.result_object_id=CAST(a.audit_log_id AS CHAR) AND i.action_key=CONCAT('media.complete.',m.private_media_id)
                AND ((a.store_id IS NULL AND i.scope_kind='user' AND i.scope_id=m.uploaded_by_user_id AND i.actor_kind='customer' AND i.actor_id=m.uploaded_by_user_id)
                  OR (a.store_id=o.store_id AND i.scope_kind='store' AND i.scope_id=o.store_id AND i.actor_kind='staff' AND i.actor_id=m.uploaded_by_staff_id))
          WHERE o.store_id=? AND m.private_media_id=? AND m.media_purpose=? AND m.media_state='verified'
                AND m.revoked_at IS NULL AND m.verified_at IS NOT NULL AND m.object_version IS NOT NULL AND m.verified_sha256 IS NOT NULL
                AND BINARY CASE m.media_purpose WHEN 'store_front' THEN o.store_front_photo_ref WHEN 'business_license' THEN o.store_business_license_ref END
                       =BINARY CAST(m.private_media_id AS CHAR)
                AND BINARY JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.object_version'))=m.object_version
          """,store,mid,purpose);
        return project(rows,actor,store,t,mid);
    }
    private Optional<MaterialPermit> prepared(Member m,MaterialTarget t,String mid){
        // A preparation grant is narrower than "any verified object in this store".
        // Require the current owner's original scoped intent AND successful completion,
        // both durable with exact receipts. This pre-V009 path does not support
        // reuse of once-bound review/history materials (that needs real history).
        var rows=http.bridge().db.rows("""
          SELECT CAST(cr.audit_log_id AS CHAR) revision,CAST(a.audit_log_id AS CHAR) attachment,
             CONVERT(v.object_key USING ascii) objkey, CONVERT(v.object_version USING ascii) ver,
             LOWER(HEX(v.verified_sha256)) sha,v.declared_mime,v.declared_size,
             JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.scanner_policy')) scanner,
                 JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.width')) width,
             JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.height')) height
          FROM private_media v JOIN store o ON o.store_id=v.store_id AND o.store_status='active'
          JOIN audit_log cr ON cr.store_id=v.store_id AND cr.actor_type='owner' AND cr.actor_id=v.uploaded_by_staff_id
                AND cr.action_key=CONCAT('media.create.',v.upload_appid) AND cr.object_type='private_media'
                AND BINARY cr.object_id=BINARY CAST(v.private_media_id AS CHAR)
          JOIN idempotency_record ci ON ci.result_object_type='audit_log' AND ci.result_code='OK' AND ci.record_state='completed'
                AND ci.result_object_id=CAST(cr.audit_log_id AS CHAR) AND ci.action_key=cr.action_key
                AND ci.scope_kind='store' AND ci.scope_id=v.store_id AND ci.actor_kind='staff' AND ci.actor_id=v.uploaded_by_staff_id
          JOIN audit_log a ON a.store_id=v.store_id AND a.actor_type='owner' AND a.actor_id=v.uploaded_by_staff_id
                AND a.action_key='media.complete' AND a.object_type='private_media'
                AND BINARY a.object_id=BINARY CAST(v.private_media_id AS CHAR)
          JOIN idempotency_record i ON i.result_object_type='audit_log' AND i.result_code='OK' AND i.record_state='completed'
                AND i.result_object_id=CAST(a.audit_log_id AS CHAR) AND i.action_key=CONCAT('media.complete.',v.private_media_id)
                AND i.scope_kind='store' AND i.scope_id=v.store_id AND i.actor_kind='staff' AND i.actor_id=v.uploaded_by_staff_id
          WHERE v.private_media_id=? AND v.upload_appid=? AND v.scope_kind='store' AND v.scope_id=v.store_id
                AND v.store_id=? AND v.uploaded_by_staff_id=? AND v.uploaded_by_user_id=? AND v.media_purpose=?
                AND v.media_state='verified' AND v.revoked_at IS NULL AND v.verified_at IS NOT NULL
                AND NOT EXISTS(SELECT 1 FROM private_media_attachment x WHERE x.private_media_id=v.private_media_id)
                AND NOT(BINARY CAST(v.private_media_id AS CHAR)<=>BINARY o.store_front_photo_ref)
                AND NOT(BINARY CAST(v.private_media_id AS CHAR)<=>BINARY o.store_business_license_ref)
                AND BINARY JSON_UNQUOTE(JSON_EXTRACT(a.new_state,'$.object_version'))=v.object_version
          """,mid,m.appId(),m.storeId(),m.staffId(),m.actorId(),SqlMediaAuthority.name(t.purpose()));
        return project(rows,m,m.storeId(),t,mid);
    }
    private Optional<MaterialPermit> project(List<Map<String,Object>> rows,Principal actor,String store,MaterialTarget t,String mid){
        if(rows.size()!=1)return Optional.empty();
        var r=rows.getFirst(); if(!http.bridge().readable(str(r,"scanner")))return Optional.empty();
        int w=Integer.parseInt(str(r,"width")),h=Integer.parseInt(str(r,"height"));int n=((Number)r.get("declared_size")).intValue();
        if(w<1||h<1||n<1||n>10*1024*1024||(long)w*h>16_000_000||
                (t.purpose()==Purpose.STORE_FRONT && (w!=h||n>3*1024*1024)))return Optional.empty();
        var sealed=new Sealed(new ObjectKey(str(r,"objkey")),str(r,"sha"),str(r,"ver"),
                SqlMediaAuthority.mime(str(r,"declared_mime")),n,w,h);
        return Optional.of(new MaterialPermit(actor,store,t,mid,str(r,"revision")+":"+str(r,"attachment"),sealed));
    }
    static Purpose purpose(String s){
        return switch(s){case "store_front"->Purpose.STORE_FRONT;case "business_license"->Purpose.BUSINESS_LICENSE;default->throw Fault.missing();};
    }
    ResponseEntity<byte[]> render(Session ref,MaterialTarget t,String mid){
        try{
            // The ticket is consumed immediately inside this one request and is
            // never exposed. A retained shared ticket cache would needlessly
            // throttle unrelated reads until old, unusable tickets expired.
            var reads=new PrivateMediaGateway(http.runtime().fs(),this,Clock.systemUTC(),http.random,1);
            var ticket=reads.issueMaterial(ref,t,Data.id(mid));http.readyIo();var bytes=reads.read(ticket.value(),ref);
            var b=ResponseEntity.ok().cacheControl(CacheControl.noStore()).header("X-Content-Type-Options","nosniff");
            markReview(b,t);
            return b.contentType(MediaType.parseMediaType(SqlMediaAuthority.mime(bytes.mime()))).body(bytes.data());
        }catch(Rejected ex){if(ex.reason()==Reason.NOT_FOUND_OR_UNAUTHORIZED)throw Fault.missing();throw Fault.unavailable();}
    }
    @GetMapping("/owner/current/{purpose}/{mid}")
    public ResponseEntity<byte[]> owner(@PathVariable String purpose,@PathVariable String mid,HttpServletRequest r){
        if(!"GET".equals(r.getMethod())||r.getQueryString()!=null)throw Fault.missing();
        var who=http.who(r);
        return render(who.ref(),new MaterialTarget(View.OWNER_CURRENT,null,Snapshot.CURRENT,purpose(purpose)),mid);
    }
    @GetMapping("/owner/prepared/{purpose}/{mid}")
    public ResponseEntity<byte[]> prepared(@PathVariable String purpose,@PathVariable String mid,HttpServletRequest r){
        if(!"GET".equals(r.getMethod())||r.getQueryString()!=null)throw Fault.missing();
        var who=http.who(r);
        return render(who.ref(),new MaterialTarget(View.OWNER_PREPARED,null,Snapshot.PREPARED,purpose(purpose)),mid);
    }
}
