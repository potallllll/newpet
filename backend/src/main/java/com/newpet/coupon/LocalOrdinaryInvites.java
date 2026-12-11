package com.newpet.coupon;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Secrets;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import com.newpet.wallet.Wallets;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.*;
import java.util.*;
import org.springframework.context.annotation.Conditional;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.*;

/** Experimental local-native candidate, not product activation or a production KMS implementation. */
@Component
@Conditional(InviteCandidateGate.class)
@Transactional(propagation=Propagation.MANDATORY)
public class LocalOrdinaryInvites {
    public static final String EVENT="invite_code.redeemed"; // Minimum in-app event; local candidate only.
    public static final String REDEEM="invite.redeem";
    private static final String CREATE="invite.create";
    private static final ZoneId CN=ZoneId.of("Asia/Shanghai");
    private final InviteTokens vault;
    private final InviteProbeClock clock;
    private final Data db;
    private final Wallets wallets;

    LocalOrdinaryInvites(Data db,Wallets wallets,Environment env,InviteTokens tokens,InviteProbeClock clock){
        InviteCandidateGate.verifyTarget(env,db);
        this.db=db;this.wallets=wallets;this.vault=tokens;this.clock=clock;
    }
    private static Fault state(){return new Fault(409,"STATE_CONFLICT");}
    private static void check(boolean b){if(!b)throw Fault.unavailable();}
    private static String val(Map<String,Object> row,String k){return row.get(k).toString();}
    private record Receipt(String id,String auditId) {}
    private Receipt receipt(String store,String kind,String user,String action,String key,byte[] digest,Instant now){
        Writes.validateKey(key);byte[] k=key.getBytes(StandardCharsets.US_ASCII);
        db.write("""
INSERT INTO idempotency_record(scope_kind,scope_id,actor_kind,actor_id,action_key,idempotency_key,request_hash,
    record_state,created_at) VALUES('store',?,?,?,?,?,?,'processing',?)
ON DUPLICATE KEY UPDATE idempotency_record_id=idempotency_record_id
""",store,kind,user,action,k,digest,utc(now));
        var r=db.one("""
SELECT CAST(idempotency_record_id AS CHAR) rid,request_hash,record_state,result_object_type,result_object_id,result_code
FROM idempotency_record WHERE scope_kind='store' AND scope_id=? AND actor_kind=? AND actor_id=?
 AND action_key=? AND idempotency_key=? FOR UPDATE
""",store,kind,user,action,k);
        if(!MessageDigest.isEqual((byte[])r.get("request_hash"),digest))throw new Fault(409,"IDEMPOTENCY_CONFLICT");
        if(!"completed".equals(r.get("record_state")))return new Receipt(val(r,"rid"),null);
        check("audit_log".equals(r.get("result_object_type"))&&"OK".equals(r.get("result_code")));
        return new Receipt(val(r,"rid"),val(r,"result_object_id"));
    }
    private String audit(String store,String actorType,String user,String action,String objType,String objId,
                         Map<String,Object> snapshot,String rid,Instant at){
        check(db.write("""
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,new_state,related_request_id,audit_created_at)
VALUES(?,?,?,?,?,?,?,?,?)
""",store,actorType,user,action,objType,objId,db.encode(snapshot),rid,utc(at))==1);
        return db.lastId();
    }
    private String original(Receipt receipt,String store,String actorType,String user,String action,String objType){
        var a=db.rows("""
SELECT object_id FROM audit_log WHERE audit_log_id=? AND store_id=? AND actor_type=? AND actor_id=?
 AND action_key=? AND object_type=? FOR SHARE
""",receipt.auditId(),store,actorType,user,action,objType);
        check(a.size()==1);return id(val(a.getFirst(),"object_id"));
    }
    private void finish(Receipt r,String audit,Instant at){
        check(db.write("""
UPDATE idempotency_record SET record_state='completed',result_object_type='audit_log',result_object_id=?,
 result_code='OK',completed_at=? WHERE idempotency_record_id=? AND record_state='processing'
""",audit,utc(at),r.id())==1);
    }
    private Map<String,Object> template(String store,String tid){
        var t=db.one(CouponTerms.SELECT+" AND coupon_template_id=? FOR SHARE",store,tid);
        if(!CouponTerms.enabled(t.get("coupon_enabled")))throw state();
        var terms=CouponTerms.publicTerms(db.decode(t.get("terms_json")));
        CouponTerms.check(terms);CouponTerms.checkReferences(db,store,terms);
        return map("coupon_name",t.get("coupon_name"),"terms",terms);
    }
    private static Map<String,Object> codeResponse(String iid,String code,Instant end){
        return map("invite_code_id",iid,"invite_code",code,"invite_code_expires_at",end.toString());
    }
    private boolean spent(String store,String invite){
        return !db.rows("SELECT coupon_instance_id FROM coupon_instance WHERE store_id=? AND source_invite_code_id=?",
                store,invite).isEmpty();
    }
    private String aad(String store,String staff,String invite,String idem,Instant due){
        return db.encode(List.of("newpet-invite-local-v07","isolated-local","customer_activity_coupon","1",store,staff,invite,idem,due.toString()));
    }
    public Map<String,Object> create(Actor a,JsonNode body,String key,String rid){
        if(!"staff".equals(a.audience())||!"merchant_owner".equals(a.role()))throw new Fault(403,"ACTION_FORBIDDEN");
        String tid=InactiveInviteActivity.ordinaryTemplate(body),store=a.store(),staff=a.staff();
        var r=receipt(store,"staff",staff,CREATE,key,Secrets.digest(db.requestJson(body)),clock.now());
        if(r.auditId()!=null){
            String iid=original(r,store,"owner",staff,CREATE,"invite_code");
            var v=db.one("""
SELECT expires_at,invite_code_digest FROM invite_code
 WHERE store_id=? AND invite_code_id=? AND created_by_staff_id=? AND invite_code_content_type='coupon' FOR UPDATE
""",store,iid,staff);
            Instant end=instant(val(v,"expires_at"));
            if(!clock.now().isBefore(end)||spent(store,iid))throw state();
            var replay=db.rows("""
SELECT kms_key_ref,wrapped_dek,nonce,ciphertext,replay_until FROM invite_replay_secret
 WHERE idempotency_record_id=? AND store_id=? AND creator_staff_id=? AND invite_code_id=? FOR SHARE
""",r.id(),store,staff,iid);
            if(replay.isEmpty())throw state();
            var s=replay.getFirst();
            check(end.equals(instant(val(s,"replay_until"))));
            String code=vault.open((byte[])s.get("kms_key_ref"),(byte[])s.get("wrapped_dek"),(byte[])s.get("nonce"),
                    (byte[])s.get("ciphertext"),aad(store,staff,iid,r.id(),end));
            check(MessageDigest.isEqual((byte[])v.get("invite_code_digest"),vault.digest(store,code)));
            if(!clock.now().isBefore(end))throw state();
            return codeResponse(iid,code,end);
        }
        var snapshot=template(store,tid);
        // The owner note is accepted for idempotency but never copied into a coupon, a notice, or the visible audit.
        if(body.has("invite_code_note"))snapshot.put("invite_code_note",body.get("invite_code_note").textValue());
        Instant now=clock.now(),end=now.plus(72,java.time.temporal.ChronoUnit.HOURS);
        String code=vault.code();
        check(db.write("""
INSERT INTO invite_code(store_id,invite_code_digest,invite_code_content_type,coupon_template_id,
 terms_snapshot,created_by_staff_id,created_at,expires_at) VALUES(?,?,'coupon',?,?,?,?,?)
""",store,vault.digest(store,code),tid,db.encode(snapshot),staff,utc(now),utc(end))==1);
        String iid=db.lastId();var sealed=vault.seal(code,aad(store,staff,iid,r.id(),end));
        check(db.write("""
INSERT INTO invite_replay_secret(idempotency_record_id,store_id,creator_staff_id,invite_code_id,
 kms_key_ref,wrapped_dek,nonce,ciphertext,sealed_at,replay_until) VALUES(?,?,?,?,?,?,?,?,?,?)
""",r.id(),store,staff,iid,sealed.keyRef(),sealed.wrapped(),sealed.nonce(),sealed.ciphertext(),utc(now),utc(end))==1);
        var proof=vault.signIssuedTerms(issuedBinding(store,staff,iid,tid,r.id(),rid,now,end,snapshot));
        String tag=Base64.getUrlEncoder().withoutPadding().encodeToString(proof.tag());
        String audit=audit(store,"owner",staff,CREATE,"invite_code",iid,
                map("invite_code_id",iid,"coupon_template_id",tid,"invite_code_expires_at",end.toString(),
                        "issued_receipt_id",r.id(),"proof_key_ref",proof.keyRef(),"issued_terms_proof",tag),rid,now);
        finish(r,audit,now);return codeResponse(iid,code,end);
    }
    private String issuedBinding(String store,String staff,String iid,String tid,String receipt,String trace,
                                 Instant issued,Instant end,Map<String,Object> snapshot){
        var publicSnapshot=map("coupon_name",snapshot.get("coupon_name"),"terms",snapshot.get("terms"));
        String deterministic=db.requestJson(db.decode(db.encode(publicSnapshot)));
        return db.encode(List.of("ordinary-issued-terms-v10",store,staff,iid,tid,receipt,trace,
                issued.toString(),end.toString(),deterministic));
    }

    private Map<String,Object> reconstructIssuedTerms(String store,String staff,String invite,String tid,
                                                        Instant issued,Instant end,JsonNode original) {
        // Issuance audit and its finished receipt are immutable through feature paths.
        // Non-locking READ_COMMITTED lookup: avoid taking issuer's receipt lock after the invite row lock.
        var proof=db.rows("""
SELECT a.new_state,a.related_request_id,CAST(r.idempotency_record_id AS CHAR) receipt_id
 FROM audit_log a JOIN idempotency_record r
 ON r.idempotency_record_id=CAST(a.new_state->>'$.issued_receipt_id' AS UNSIGNED)
 AND a.new_state->>'$.issued_receipt_id'=CAST(r.idempotency_record_id AS CHAR)
 AND r.scope_kind='store' AND r.scope_id=a.store_id AND r.actor_kind='staff' AND r.actor_id=a.actor_id
 AND r.action_key='invite.create' AND r.record_state='completed' AND r.result_code='OK'
 AND r.result_object_type='audit_log' AND r.result_object_id=CAST(a.audit_log_id AS CHAR)
 AND r.completed_at=a.audit_created_at
 WHERE a.store_id=? AND a.actor_type='owner' AND a.actor_id=? AND a.action_key='invite.create'
 AND a.object_type='invite_code' AND a.object_id=? AND a.audit_created_at=?
""",store,staff,invite,utc(issued));
        if(proof.size()!=1)throw state();
        var a=db.decode(proof.getFirst().get("new_state"));
        var keyRef=a.path("proof_key_ref");
        var proofTag=a.path("issued_terms_proof");
        // Never infer which key a pre-versioned or incomplete record might have used.
        if(!keyRef.isTextual()||!proofTag.isTextual())throw state();
        String tag=proofTag.textValue();
        if(!invite.equals(a.path("invite_code_id").asText())||!tid.equals(a.path("coupon_template_id").asText())
                ||!end.toString().equals(a.path("invite_code_expires_at").asText())
                ||!tag.matches("[A-Za-z0-9_-]{43}"))throw state();
        Map<String,Object> issuedSnapshot;
        try{
            if(!original.has("terms"))throw Fault.bad();
            var terms=CouponTerms.publicTerms(original);
            CouponTerms.check(terms);
            CouponTerms.checkReferences(db,store,terms);
            issuedSnapshot=map("coupon_name",text(original,"coupon_name",100),"terms",terms);
        }catch(Fault unverifiable){throw state();}
        byte[] decoded=Base64.getUrlDecoder().decode(tag);
        String canon=Base64.getUrlEncoder().withoutPadding().encodeToString(decoded);
        if(!canon.equals(tag)||!vault.verifyIssuedTerms(keyRef.textValue(),issuedBinding(store,staff,invite,tid,
                val(proof.getFirst(),"receipt_id"),val(proof.getFirst(),"related_request_id"),issued,end,issuedSnapshot),decoded))
            throw state();
        return issuedSnapshot;
    }

    private Map<String,Object> instance(String store,String cust,String id,byte[] originalCodeFingerprint){
        var row=db.one("""
SELECT CAST(i.coupon_instance_id AS CHAR) coupon_instance_id,CAST(i.coupon_template_id AS CHAR) coupon_template_id,
 i.entitlement_kind,i.coupon_source_type,i.valid_from,i.valid_until,i.terms_snapshot,
 CASE WHEN EXISTS (SELECT 1 FROM coupon_redemption r WHERE r.store_id=i.store_id AND r.coupon_instance_id=i.coupon_instance_id)
 THEN 'used' WHEN i.removed_at IS NOT NULL THEN 'removed'
 WHEN i.valid_until<=UTC_TIMESTAMP(3) OR i.valid_from>UTC_TIMESTAMP(3) THEN 'expired'
 WHEN EXISTS (SELECT 1 FROM coupon_settlement_lock l WHERE l.store_id=i.store_id AND l.coupon_instance_id=i.coupon_instance_id
 AND l.lock_expires_at>UTC_TIMESTAMP(3)) THEN 'locked' ELSE 'available' END coupon_status
FROM coupon_instance i JOIN invite_code v ON v.store_id=i.store_id AND v.invite_code_id=i.source_invite_code_id
 AND v.invite_code_content_type='coupon' AND v.coupon_template_id=i.coupon_template_id
WHERE i.store_id=? AND i.customer_id=? AND i.coupon_instance_id=? AND i.coupon_source_type='invite_code'
 AND i.entitlement_kind='coupon' AND v.invite_code_digest=?
""",store,cust,id,originalCodeFingerprint);
        var snap=db.decode(row.remove("terms_snapshot"));var name=snap.path("coupon_name");var terms=CouponTerms.publicTerms(snap);
        check(name.isTextual()&&!name.textValue().isBlank());
        row.put("coupon_name",name.textValue());row.put("terms",terms);row.put("invite_code_activity_description",null);
        return row;
    }
    public Map<String,Object> redeem(Actor a,String store,JsonNode body,String key,String rid){
        if(!"customer".equals(a.audience()))throw new Fault(403,"APP_AUDIENCE_MISMATCH");
        fields(body,"invite_code");
        String code=text(body,"invite_code",64);
        if(code.codePoints().anyMatch(ch->Character.isWhitespace(ch)||Character.isSpaceChar(ch)))throw Fault.bad();
        // Existing current relationship; never derives a write identity from a request field.
        // A real first-binding flow is deliberately a separate gate.
        String cust=wallets.ownCustomer(a,store);
        if(cust==null)throw new Fault(409,"CUSTOMER_LINK_REQUIRED");
        byte[] fp=vault.digest(store,code);
        var r=receipt(store,"customer",a.user(),REDEEM,key,fp,clock.now());
        // The audit points to a fact, but the fact must still originate from THIS requested code.
        // Another coupon for this very same customer/store must not satisfy a broken receipt.
        if(r.auditId()!=null)
            return instance(store,cust,original(r,store,"customer",a.user(),REDEEM,"coupon_instance"),fp);
        var x=db.one("""
SELECT CAST(invite_code_id AS CHAR) id,CAST(coupon_template_id AS CHAR) template,
 CAST(created_by_staff_id AS CHAR) issuer,created_at,expires_at,terms_snapshot,invite_code_content_type
 FROM invite_code WHERE store_id=? AND invite_code_digest=? FOR UPDATE
""",store,fp);
        String iid=val(x,"id");
        if(!"coupon".equals(x.get("invite_code_content_type"))||spent(store,iid)||!clock.now().isBefore(instant(val(x,"expires_at"))))throw state();
        String tid=val(x,"template");
        // Today's template controls eligibility only; it never supplies the promised historical terms.
        template(store,tid);
        var promised=reconstructIssuedTerms(store,val(x,"issuer"),iid,tid,
                instant(val(x,"created_at")),instant(val(x,"expires_at")),db.decode(x.get("terms_snapshot")));
        Instant at=clock.now();
        if(!at.isBefore(instant(val(x,"expires_at"))))throw state();
        Instant end=at.atZone(CN).plusMonths(1).toInstant();
        check(db.write("""
INSERT INTO coupon_instance(store_id,customer_id,coupon_template_id,source_invite_code_id,
 coupon_source_type,entitlement_kind,terms_snapshot,valid_from,valid_until)
VALUES(?,?,?,?,'invite_code','coupon',?,?,?)
""",store,cust,tid,iid,db.encode(promised),utc(at),utc(end))==1);
        String coupon=db.lastId();
        String audit=audit(store,"customer",a.user(),REDEEM,"coupon_instance",coupon,
                map("coupon_instance_id",coupon,"valid_from",at.toString(),"valid_until",end.toString()),rid,at);
        check(db.write("""
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,?,?,?,?,?)
""",store,EVENT+":"+store+":"+coupon,EVENT,coupon,db.encode(map("audit_log_id",audit)),utc(at),utc(at))==1);
        finish(r,audit,at);
        return instance(store,cust,coupon,fp);
    }
}
