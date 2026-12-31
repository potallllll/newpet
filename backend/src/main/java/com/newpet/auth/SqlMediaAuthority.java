package com.newpet.auth;

import static com.newpet.core.Data.map;
import com.newpet.core.*;
import com.newpet.media.MediaIntentInput;
import com.newpet.media.MediaIntentInput.*;
import com.newpet.media.localpilot.PrivateFilesystemStore;
import com.newpet.media.localpilot.PrivateMediaGateway;
import com.newpet.media.localpilot.PrivateFilesystemStore.*;
import com.newpet.media.localpilot.PrivateMediaGateway.*;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.transaction.TransactionDefinition;
import java.security.SecureRandom;
import java.time.*;
import java.util.*;

/** SQL authorization for private original bytes; no implicit authority comes from their mere existence.
 * No V009; do not infer historical approval materials from current attachments. */
final class SqlMediaAuthority implements Authority {
    final Data db; final Writes writes; final Secrets secrets; final TransactionTemplate tx;
    final PrivateMediaGateway gw; final String scannerPolicy; final Set<String> readablePolicies; final Instant scanFrom,scanUntil; final SecureRandom random=new SecureRandom();
    SqlMediaAuthority(Data db,Writes w,Secrets secrets,PlatformTransactionManager tm,PrivateFilesystemStore fs,String policy,Set<String> previous,Instant scanFrom,Instant scanUntil){
        this.scanFrom=scanFrom;this.scanUntil=scanUntil;
        var policies=new HashSet<String>(previous);policies.add(policy);readablePolicies=Set.copyOf(policies);
        this.db=db;this.writes=w;this.secrets=secrets;this.scannerPolicy=policy;
        tx=new TransactionTemplate(tm);tx.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        gw=new PrivateMediaGateway(fs,this,Clock.systemUTC(),random,4096);
    }
    static String str(Map<String,Object> r,String k){return Objects.toString(r.get(k),null);}
    boolean readable(String policy){return policy!=null && readablePolicies.contains(policy);}
    static String name(Enum<?> e){return e.name().toLowerCase(Locale.ROOT);}
    static String mime(Mime m){return switch(m){case JPEG->"image/jpeg";case PNG->"image/png";case WEBP->"image/webp";};}
    static Mime mime(String s){return switch(s){case "image/jpeg"->Mime.JPEG;case "image/png"->Mime.PNG;default->throw Fault.unavailable();};}
    static Instant ts(Map<String,Object> r,String k){return Instant.parse(str(r,k));}
    static boolean doc(Purpose p){return p==Purpose.STORE_FRONT||p==Purpose.BUSINESS_LICENSE;}
    record Who(Sessions.Actor actor,MiniSession ref){}
    // Actual dependency predicates mirror Sessions.require (without renewal). A digest is not an authentication credential.
    // Authorization queries at logical DB commit run with shared source locks; external body/scan never holds them.
    Optional<Principal> principal(MiniSession ref,boolean registration,boolean lock){
        String l=lock?" FOR SHARE":"";
        var list=db.rows("""
          SELECT t.appid,t.app_audience,CAST(t.platform_user_id AS CHAR) uid,CAST(t.store_id AS CHAR) sid,
             CAST(t.staff_id AS CHAR) eid,t.staff_session_generation sg,t.store_staff_session_generation tg,
             LEAST(t.idle_expires_at,t.hard_expires_at) ends
          FROM auth_miniapp_session t JOIN auth_wechat_app app ON app.appid=t.appid AND app.enabled
          JOIN auth_miniapp_issuer issuer ON issuer.appid=app.appid
          JOIN platform_user u ON u.platform_user_id=t.platform_user_id AND u.auth_version=t.auth_version AND u.account_status='active'
          WHERE t.token_digest=UNHEX(?) AND t.session_epoch=? AND t.revoked_at IS NULL
             AND UTC_TIMESTAMP(3)<LEAST(t.idle_expires_at,t.hard_expires_at)
          """+l,ref.digest(),secrets.epoch);
        if(list.size()!=1)return Optional.empty();var t=list.getFirst();String u=str(t,"uid"),aud=str(t,"app_audience"),app=str(t,"appid");Instant end=ts(t,"ends");
        if(registration){
            // The explicit registration action is separate from a generic customer media upload.
            if(!"customer".equals(aud)||t.get("sid")!=null||t.get("eid")!=null||
              !db.rows("SELECT staff_id FROM active_staff_membership WHERE platform_user_id=?"+l,u).isEmpty())return Optional.empty();
            return Optional.of(new Registration(ref,app,aud,u,end));
        }
        if("customer".equals(aud)&&t.get("sid")==null&&t.get("eid")==null)return Optional.of(new Customer(ref,app,u,end));
        if(!"staff".equals(aud)||t.get("sid")==null||t.get("eid")==null)return Optional.empty();
        var ms=db.rows("""
           SELECT m.staff_role FROM active_staff_membership m
           JOIN store o ON o.store_id=m.store_id AND o.store_status='active'
           JOIN staff e ON e.store_id=m.store_id AND e.staff_id=m.staff_id AND e.platform_user_id=m.platform_user_id
                       AND e.staff_role=m.staff_role AND e.staff_status='active'
           WHERE m.platform_user_id=? AND m.store_id=? AND m.staff_id=? AND e.staff_session_generation=? AND o.store_staff_session_generation=?
           """+l,u,t.get("sid"),t.get("eid"),t.get("sg"),t.get("tg"));
        return ms.size()==1?Optional.of(new Member(ref,app,u,str(t,"sid"),str(t,"eid"),str(ms.getFirst(),"staff_role"),end)):Optional.empty();
    }
    static Fault conflict(){return new Fault(409,"STATE_CONFLICT");}
    static Fault forbidden(){return new Fault(403,"ACTION_FORBIDDEN");}
    record Asset(String id,String kind,String scope,String user,String staff,String app,String state,ObjectKey key,MediaIntentInput input,Instant issued,Instant deadline,String version,String sha){}
    Optional<Asset> asset(String id,boolean lock){
        Data.id(id);
        var rows=db.rows("""
          SELECT private_media_id,scope_kind,scope_id,uploaded_by_user_id,uploaded_by_staff_id,upload_appid,
            media_purpose,media_state,CONVERT(object_key USING ascii) k,declared_mime,declared_size,issued_at,upload_expires_at,
            CONVERT(object_version USING ascii) ver,LOWER(HEX(verified_sha256)) sha
          FROM private_media WHERE private_media_id=? AND media_purpose IN ('service_photo','store_front','business_license')
          """+(lock?" FOR UPDATE":""),id);
        if(rows.isEmpty())return Optional.empty();var r=rows.getFirst();return Optional.of(new Asset(id,str(r,"scope_kind"),str(r,"scope_id"),
            str(r,"uploaded_by_user_id"),str(r,"uploaded_by_staff_id"),str(r,"upload_appid"),str(r,"media_state"),new ObjectKey(str(r,"k")),
            new MediaIntentInput(Purpose.valueOf(str(r,"media_purpose").toUpperCase(Locale.ROOT)),mime(str(r,"declared_mime")),((Number)r.get("declared_size")).intValue()),
            ts(r,"issued_at"),ts(r,"upload_expires_at"),str(r,"ver"),str(r,"sha")));
    }
    static boolean owns(Principal p,Asset a){
        if(!p.actorId().equals(a.user()))return false;
        if(p instanceof Registration r)return doc(a.input().purpose())&&a.kind().equals("user")&&r.appId().equals(a.app())&&r.actorId().equals(a.scope());
        return p instanceof Member m && a.kind().equals("store")&&a.scope().equals(m.storeId())&&a.app().equals(m.appId())&&m.staffId().equals(a.staff())
             &&(a.input().purpose()==Purpose.SERVICE_PHOTO||doc(a.input().purpose())&&"merchant_owner".equals(m.role()));
    }
    static String app(Principal p){return p instanceof Member m?m.appId():((Registration)p).appId();}
    enum Flow { SERVICE, FIRST_STORE, OWNER_MATERIAL }
    static boolean purposeFor(Flow flow, Purpose p){return flow==Flow.SERVICE?p==Purpose.SERVICE_PHOTO:doc(p);}
    static boolean actorFor(Flow flow, Principal p){return switch(flow){
        case FIRST_STORE -> p instanceof Registration;
        case SERVICE -> p instanceof Member;
        case OWNER_MATERIAL -> p instanceof Member m && "merchant_owner".equals(m.role());
    };}
    String reserve(Who who,MediaIntentInput input,String key,String requestId,Flow flow){
        boolean registration=flow==Flow.FIRST_STORE;
        Writes.validateKey(key);boolean purpose=purposeFor(flow,input.purpose());
        if(!purpose||input.mime()==Mime.WEBP||input.size()>10*1024*1024)throw new Fault(422,"BUSINESS_RULE_VIOLATION");
        return tx.execute(st->{
            var p=principal(who.ref(),registration,true).orElseThrow(SqlMediaAuthority::forbidden);
            if(!actorFor(flow,p))throw forbidden();
            String store=p instanceof Member m?m.storeId():null;
            var normalized=map("purpose",name(input.purpose()),"mime",mime(input.mime()),"bytes",input.size(),"app",app(p));
            var result=writes.recorded(who.actor(),store,"media.create."+app(p),null,key,normalized,requestId,null,"private_media",null,
                v->v.get("media_id").toString(),()->{
                  var now=db.now();db.write("""
                    INSERT INTO private_media(scope_kind,scope_id,owner_user_id,store_id,uploaded_by_user_id,uploaded_by_staff_id,upload_appid,media_purpose,
                    object_key,media_state,declared_mime,declared_size,issued_at,upload_expires_at)
                    VALUES(?,?,?,?,?,?,?,?,?,'pending',?,?,?,?)
                    """,registration?"user":"store",registration?p.actorId():store,registration?p.actorId():null,store,p.actorId(),
                    p instanceof Member m?m.staffId():null,app(p),name(input.purpose()),ObjectKey.allocate(random).value(),mime(input.mime()),input.size(),
                    Data.utc(now),Data.utc(now.plusSeconds(600)));
                  return map("media_id",db.lastId());
                },ignored->{});
            var a=asset((String)result.get("media_id"),true).orElseThrow(Fault::missing);
            if(!owns(p,a))throw Fault.missing(); if(!a.state().equals("pending")||!db.now().isBefore(a.deadline()))throw conflict();
            return a.id();
        });
    }
    public Optional<UploadPermit> pendingUpload(MiniSession ref,String id){
        var a=asset(id,false).orElse(null);
        if(a==null||!"pending".equals(a.state())||!db.now().isBefore(a.deadline()))return Optional.empty();
        return principal(ref,a.kind().equals("user"),false).filter(p->owns(p,a)).map(p->new UploadPermit(p,id,a.kind(),a.scope(),a.key(),a.input(),a.issued(),a.deadline()));
    }
    void complete(Who who,String id,String key,String rid,Flow flow){
        boolean reg=flow==Flow.FIRST_STORE;
        Writes.validateKey(key);
        var p=principal(who.ref(),reg,false).orElseThrow(Fault::missing);
        if(!actorFor(flow,p))throw Fault.missing();
        var original=asset(id,false).filter(a->purposeFor(flow,a.input().purpose())&&owns(p,a)&&reg==a.kind().equals("user")).orElseThrow(Fault::missing);
        if("revoked".equals(original.state()))throw Fault.missing();
        // Never hold DB/business locks across object I/O or the scanner. SQL is authoritative, not existence on disk.
        Sealed sealed=null;
        if(original.state().equals("pending")){
            try{sealed=gw.seal(who.ref(),id);}
            catch(Rejected failure){
                // A concurrent same-key completion may win between the physical checks.
                // Only the completed, authorized SQL receipt can convert this into a replay.
                if(!asset(id,false).filter(a->"verified".equals(a.state())&&owns(p,a)).isPresent())throw failure;
            }
        }
        final Sealed physical=sealed;
        tx.executeWithoutResult(st->{
            var active=principal(who.ref(),reg,true).orElseThrow(Fault::missing);
            var a=asset(id,true).filter(v->owns(active,v)).orElseThrow(Fault::missing);
            if(!original.key().equals(a.key())||!original.input().equals(a.input())||!original.issued().equals(a.issued())||"revoked".equals(a.state()))throw Fault.missing();
            String store=active instanceof Member m?m.storeId():null;
            var result=writes.recorded(who.actor(),store,"media.complete",id,key,map("id",id,"app",app(active)),rid,null,"private_media",null,
               v->id,()->{
                    var now=db.now();
                    if(now.isBefore(scanFrom)||!now.isBefore(scanUntil))throw Fault.unavailable();
                    if(physical==null||!a.state().equals("pending")||!now.isBefore(a.deadline())||!now.isBefore(active.validUntil()))throw conflict();
                    if(!a.key().equals(physical.key())||physical.byteCount()!=a.input().size()||physical.mime()!=a.input().mime())throw Fault.unavailable();
                    if(db.write("""
                       UPDATE private_media SET media_state='verified',object_version=?,verified_sha256=UNHEX(?),verified_at=UTC_TIMESTAMP(3)
                       WHERE private_media_id=? AND object_key=? AND media_state='pending' AND UTC_TIMESTAMP(3)<upload_expires_at AND UTC_TIMESTAMP(3)<? AND UTC_TIMESTAMP(3)>=? AND UTC_TIMESTAMP(3)<?
                       """,physical.version(),physical.sha256(),id,a.key().value(),Data.utc(active.validUntil()),Data.utc(scanFrom),Data.utc(scanUntil))!=1)throw conflict();
                    return map("media_id",id,"width",physical.width(),"height",physical.height(),"scanner_policy",scannerPolicy,"object_version",physical.version());
               },ignored->{});
            var done=asset(id,true).orElseThrow(Fault::missing);
            if(!"verified".equals(done.state())||!Objects.equals(done.version(),result.get("object_version"))
                ||!("v1-"+done.sha()).equals(done.version()))throw Fault.missing();
        });
    }
    public Optional<DownloadPermit> currentDownload(MiniSession ref,String id){
        var p=principal(ref,false,false).orElse(null); if(p==null)return Optional.empty();
        var a=asset(id,false).orElse(null);
        if(a==null||!a.state().equals("verified")||!a.kind().equals("store")||a.input().purpose()!=Purpose.SERVICE_PHOTO)return Optional.empty();
        var rows=db.rows("""
            SELECT att.media_attachment_id,att.resource_id,CONVERT(att.resource_slot USING ascii) slot,
                r.service_internal_status status,r.result_revision,sm.media_side,c.binding_state,c.platform_user_id,p.owner_platform_user_id,
                JSON_UNQUOTE(JSON_EXTRACT(audit.new_state,'$.object_version')) receipt_version,
                JSON_EXTRACT(audit.new_state,'$.width') width,JSON_EXTRACT(audit.new_state,'$.height') height,
                JSON_UNQUOTE(JSON_EXTRACT(audit.new_state,'$.scanner_policy')) scanner
            FROM private_media m JOIN private_media_attachment att ON m.private_media_id=att.private_media_id
              AND att.scope_kind=m.scope_kind AND att.scope_id=m.scope_id AND att.media_purpose=m.media_purpose AND att.detached_at IS NULL AND att.resource_kind='service_record'
            JOIN service_record r ON r.store_id=m.store_id AND r.service_record_id=att.resource_id
            JOIN service_media sm ON sm.store_id=r.store_id AND sm.service_record_id=r.service_record_id
              AND att.resource_slot=CONCAT(sm.comparison_group,':',sm.media_side) AND sm.media_ref=CAST(m.private_media_id AS CHAR)
            JOIN consumption_order o ON o.store_id=r.store_id AND o.order_id=r.order_id
            JOIN store_customer c ON c.store_id=o.store_id AND c.customer_id=o.customer_id
            JOIN store_pet p ON p.store_id=r.store_id AND p.store_pet_id=r.store_pet_id AND p.customer_id=c.customer_id
            JOIN audit_log audit ON audit.store_id=m.store_id AND audit.action_key='media.complete' AND audit.object_type='private_media'
              AND BINARY audit.object_id=BINARY CAST(m.private_media_id AS CHAR) AND audit.actor_id=m.uploaded_by_staff_id AND audit.actor_type IN ('owner','staff')
            JOIN idempotency_record receipt ON receipt.scope_kind='store' AND receipt.scope_id=m.store_id AND receipt.actor_kind='staff'
              AND receipt.actor_id=m.uploaded_by_staff_id AND receipt.action_key=CONCAT('media.complete.',m.private_media_id)
              AND receipt.record_state='completed' AND receipt.result_code='OK' AND receipt.result_object_type='audit_log'
              AND BINARY receipt.result_object_id=BINARY CAST(audit.audit_log_id AS CHAR)
            WHERE m.private_media_id=? AND m.media_state='verified' AND m.revoked_at IS NULL
            """,id);
        if(rows.size()!=1)return Optional.empty();var s=rows.getFirst();
        if(p instanceof Member m){if(!m.storeId().equals(a.scope()))return Optional.empty();}
        else if(!(p instanceof Customer)||!p.actorId().equals(str(s,"platform_user_id"))||!p.actorId().equals(str(s,"owner_platform_user_id"))||!"bound".equals(str(s,"binding_state"))
            ||!("completed".equals(str(s,"status"))||"in_progress".equals(str(s,"status"))&&(((Number)s.get("result_revision")).longValue()==0||"before".equals(str(s,"media_side")))))return Optional.empty();
        if(!a.version().equals(str(s,"receipt_version"))||!readable(str(s,"scanner")))return Optional.empty();
        var object=new Sealed(a.key(),a.sha(),a.version(),a.input().mime(),a.input().size(),Integer.parseInt(str(s,"width")),Integer.parseInt(str(s,"height")));
        return Optional.of(new DownloadPermit(p,id,"store",a.scope(),a.input().purpose(),str(s,"media_attachment_id"),"service_record",str(s,"resource_id"),str(s,"slot"),object));
    }
    public Optional<MaterialPermit> currentMaterial(Session s,MaterialTarget t,String id){return Optional.empty();} // No V009 historical snapshot source. Fail closed.
}
