package com.newpet.media.localpilot;

import com.newpet.media.MediaIntentInput;

import java.security.SecureRandom;
import java.time.*;
import java.util.*;
import static com.newpet.media.localpilot.PrivateFilesystemStore.*;

/**
 * Test-pilot, process-local opaque capabilities for a private byte gateway.
 * Not an endpoint or a Spring bean. A real authority must read the current SQL
 * session, tenant, intent, attachment, purpose, order/pet/visibility and version.
 * No long-lived object URLs, credentials or capabilities in database/audit.
 */
public final class PrivateMediaGateway {
    private static final Duration UPLOAD=Duration.ofMinutes(10), DOWNLOAD=Duration.ofSeconds(60);
    // References are issued by the appropriate authentication layer, never decoded
    // from client role/app/store claims. Identical digest text in different realms is unequal.
    public sealed interface Session permits MiniSession, AdminSession {}
    public record MiniSession(String digest) implements Session {
        public MiniSession { checkDigest(digest); }
        @Override public String toString(){return "MiniSession[redacted]";}
    }
    public record AdminSession(String digest) implements Session {
        public AdminSession {checkDigest(digest);}
        @Override public String toString(){return "AdminSession[redacted]";}
    }
    private static void checkDigest(String d){if(d==null||!d.matches("[0-9a-f]{64}"))throw invalid();}
    private static void mini(MiniSession s,String appId,String actorId,Instant validUntil){
        if(s==null||appId==null||!appId.matches("wx[0-9a-fA-F]{16}")||!id(actorId)||validUntil==null)throw invalid();
    }
    public sealed interface Principal permits Customer,Member,Registration,Reviewer {
        Session session(); String actorId(); Instant validUntil();
    }
    public record Customer(MiniSession session,String appId,String actorId,Instant validUntil) implements Principal{
        public Customer{mini(session,appId,actorId,validUntil);}
        @Override public String toString(){return "Customer[redacted]";}
    }
    public record Member(MiniSession session,String appId,String actorId,String storeId,String staffId,String role,Instant validUntil) implements Principal{
        public Member{mini(session,appId,actorId,validUntil);if(!id(storeId)||!id(staffId)||!("merchant_owner".equals(role)||"store_staff".equals(role)))throw invalid();}
        boolean owner(){return "merchant_owner".equals(role);}
        @Override public String toString(){return "Member[redacted]";}
    }
    /** Explicit server-authorized first-store entry operation, not an ordinary customer
     * or a fabricated active employment. The SQL bridge must verify the real session,
     * registration workflow, original pending intent and absence of a conflicting
     * membership on EACH lookup. No store ID, employment, staff role or extra ticket. */
    public record Registration(MiniSession session,String appId,String sourceAudience,String actorId,Instant validUntil) implements Principal{
        public Registration{mini(session,appId,actorId,validUntil);if(!("customer".equals(sourceAudience)||"staff".equals(sourceAudience)))throw invalid();}
        @Override public String toString(){return "Registration[redacted]";}
    }
    /** Independent platform_admin PK + authenticated admin session. Never a WeChat app/user.
     * Authority must recheck admin status, auth version, epoch, revocation and expiry. */
    public record Reviewer(AdminSession session,String actorId,Instant validUntil) implements Principal{
        public Reviewer{if(session==null||!id(actorId)||validUntil==null)throw invalid();}
        @Override public String toString(){return "Reviewer[redacted]";}
    }
    public interface Authority {
        Optional<UploadPermit> pendingUpload(MiniSession session,String mediaId);
        Optional<DownloadPermit> currentDownload(MiniSession session,String mediaId);
        /** Resolve this EXACT route/context/snapshot/purpose slot to its real media.
         * Never fall back between current/submitted/base. Null, mismatched or revoked
         * source is absent. A legitimate retained historical projection does NOT require
         * an active attachment; match its selected slot, owner, purpose and immutable object. */
        Optional<MaterialPermit> currentMaterial(Session session,MaterialTarget target,String mediaId);
    }
    public record UploadPermit(Principal principal,String mediaId,String scopeKind,String scopeId,
                               ObjectKey key,MediaIntentInput declaration,Instant issuedAt,Instant uploadDeadline) {
        public UploadPermit {
            if(principal==null||!id(mediaId)||!scope(scopeKind,scopeId)||key==null||declaration==null
                    ||issuedAt==null||uploadDeadline==null||!uploadDeadline.equals(issuedAt.plus(UPLOAD)))throw invalid();
            PrivateFilesystemStore.policy(declaration);
            boolean allowed=switch(principal){
                case Registration e -> "user".equals(scopeKind)&&scopeId.equals(e.actorId())&&privateOriginal(declaration.purpose());
                case Member m -> "store".equals(scopeKind)&&scopeId.equals(m.storeId())
                        &&(declaration.purpose()==MediaIntentInput.Purpose.SERVICE_PHOTO||(m.owner()&&privateOriginal(declaration.purpose())));
                default -> false;
            };
            if(!allowed)throw invalid();
        }
        @Override public String toString(){return "UploadPermit[redacted]";}
    }
    /** Service photos only. Private store materials have no generic by-ID read. */
    public record DownloadPermit(Principal principal,String mediaId,String scopeKind,String scopeId,
                                 MediaIntentInput.Purpose purpose,String attachmentId,String resourceKind,
                                 String resourceId,String slot,Sealed object) {
        public DownloadPermit {
            if(!(principal instanceof Member||principal instanceof Customer)||!id(mediaId)||!"store".equals(scopeKind)||!id(scopeId)
                    ||purpose!=MediaIntentInput.Purpose.SERVICE_PHOTO||!id(attachmentId)||!"service_record".equals(resourceKind)
                    ||!id(resourceId)||slot==null||slot.isBlank()||object==null
                    ||principal instanceof Member m&&!scopeId.equals(m.storeId()))throw invalid();
        }
        @Override public String toString(){return "DownloadPermit[redacted]";}
    }
    public enum View { PLATFORM_REVIEW, OWNER_CHANGE, OWNER_CURRENT, OWNER_PREPARED }
    public enum Snapshot { CURRENT, SUBMITTED, BASE, PREPARED }
    /** The context is a review_item_id for platform, a change_id for owner changes,
     * and absent for current/prepared owner routes. Tenant comes only from authority. */
    public record MaterialTarget(View view,String contextId,Snapshot snapshot,MediaIntentInput.Purpose purpose){
        public MaterialTarget{
            if(view==null||snapshot==null||!privateOriginal(purpose))throw invalid();
            boolean valid=switch(view){
                case PLATFORM_REVIEW -> id(contextId)&&snapshot!=Snapshot.PREPARED;
                case OWNER_CHANGE -> id(contextId)&&(snapshot==Snapshot.SUBMITTED||snapshot==Snapshot.BASE);
                case OWNER_CURRENT -> contextId==null&&snapshot==Snapshot.CURRENT;
                case OWNER_PREPARED -> contextId==null&&snapshot==Snapshot.PREPARED;
            };
            if(!valid)throw invalid();
        }
    }
    /** A trusted immutable projection from the requested slot, not an attachment
     * fabricated to stand in for a historical snapshot or prepared owner object.
     * sourceRevision is the persisted revision of the selected source (or an
     * immutable verified object version for a prepared material). */
    public record MaterialPermit(Principal principal,String storeId,MaterialTarget selectedSlot,String selectedMediaId,
                                 String sourceRevision,Sealed object) {
        public MaterialPermit{
            if(!id(storeId)||selectedSlot==null||!id(selectedMediaId)||sourceRevision==null||sourceRevision.isBlank()||object==null)throw invalid();
            if(selectedSlot.view()==View.PLATFORM_REVIEW){
                if(!(principal instanceof Reviewer))throw invalid();
            }else if(!(principal instanceof Member m&&m.owner()&&m.storeId().equals(storeId)))throw invalid();
        }
        @Override public String toString(){return "MaterialPermit[redacted]";}
    }
    public record Ticket(String value,Instant expiresAt){
        @Override public String toString(){return "Ticket[redacted]";}
    }
    public record Bytes(byte[] data,MediaIntentInput.Mime mime) {
        public Bytes{data=data.clone();Objects.requireNonNull(mime);}
        @Override public byte[] data(){return data.clone();}
        @Override public String toString(){return "Bytes[redacted]";}
    }
    private sealed interface Grant permits Upload,Download,Material {Instant expires();}
    private record Upload(UploadPermit permit,Instant expires)implements Grant{}
    private record Download(DownloadPermit permit,Instant expires)implements Grant{}
    private record Material(MaterialPermit permit,Instant expires)implements Grant{}
    private final UploadIngress.Budget ingress;
    private final PrivateFilesystemStore store;
    private final Authority authority;
    private final Clock clock;
    private final SecureRandom random;
    private final int limit;
    private final Map<String,Grant> tickets=new HashMap<>();
    public PrivateMediaGateway(PrivateFilesystemStore store,Authority authority,Clock clock,SecureRandom random,int limit){
        this(store,authority,clock,random,limit,UploadIngress.PROCESS);
    }
    PrivateMediaGateway(PrivateFilesystemStore store,Authority authority,Clock clock,SecureRandom random,int limit,UploadIngress.Budget ingress){
        this.ingress=Objects.requireNonNull(ingress);this.store=Objects.requireNonNull(store);this.authority=Objects.requireNonNull(authority);
        this.clock=Objects.requireNonNull(clock);this.random=Objects.requireNonNull(random);
        if(limit<1||limit>100_000)throw invalid();this.limit=limit;
    }
    private static boolean id(String s){return s!=null&&s.matches("[1-9][0-9]{0,19}")&&(s.length()<20||s.compareTo("18446744073709551615")<=0);}
    private static boolean privateOriginal(MediaIntentInput.Purpose p){return p==MediaIntentInput.Purpose.STORE_FRONT||p==MediaIntentInput.Purpose.BUSINESS_LICENSE;}
    private static boolean scope(String kind,String id){return ("store".equals(kind)||"user".equals(kind))&&id(id);}
    private Instant now(){return clock.instant();}
    private static Instant min(Instant a,Instant b){return a.isBefore(b)?a:b;}
    private static void fresh(Instant now,Instant expiry){if(!now.isBefore(expiry))throw missing();}
    private UploadPermit findUpload(MiniSession session,String mediaId){
        if(session==null||!id(mediaId))throw missing();
        try{return authority.pendingUpload(session,mediaId).orElseThrow(PrivateFilesystemStore::missing);}
        catch(Rejected e){throw e;}catch(RuntimeException e){throw unavailable();}
    }
    private DownloadPermit findDownload(MiniSession session,String mediaId){
        if(session==null||!id(mediaId))throw missing();
        try{return authority.currentDownload(session,mediaId).orElseThrow(PrivateFilesystemStore::missing);}
        catch(Rejected e){throw e;}catch(RuntimeException e){throw unavailable();}
    }
    private void checkUpload(UploadPermit p,Instant expires){
        fresh(now(),expires);fresh(now(),p.principal().validUntil());fresh(now(),p.uploadDeadline());
        if(!p.equals(findUpload((MiniSession)p.principal().session(),p.mediaId())))throw missing();
        fresh(now(),expires);
    }
    private void checkDownload(DownloadPermit p,Instant expires){
        fresh(now(),expires);fresh(now(),p.principal().validUntil());
        if(!p.equals(findDownload((MiniSession)p.principal().session(),p.mediaId())))throw missing();
        fresh(now(),expires);
    }
    private synchronized Ticket add(Grant grant){
        Instant n=now();tickets.entrySet().removeIf(e->!n.isBefore(e.getValue().expires()));
        fresh(n,grant.expires());
        if(tickets.size()>=limit)throw unavailable();
        // A bounded loop prevents an accidental broken RNG from spinning indefinitely.
        for(int i=0;i<8;i++){
            byte[] raw=new byte[32];random.nextBytes(raw);
            String key=Base64.getUrlEncoder().withoutPadding().encodeToString(raw);
            if(tickets.putIfAbsent(key,grant)==null)return new Ticket(key,grant.expires());
        }
        throw unavailable();
    }
    private synchronized Grant get(String key){
        if(key==null||!key.matches("[A-Za-z0-9_-]{43}"))throw missing();
        Grant grant=tickets.get(key);
        if(grant==null)throw missing();
        if(!now().isBefore(grant.expires())){tickets.remove(key);throw missing();}
        return grant;
    }
    public Ticket issueUpload(MiniSession session,String mediaId) {
        UploadPermit p=findUpload(session,mediaId);
        if(!session.equals(p.principal().session())||!mediaId.equals(p.mediaId())||p.issuedAt().isAfter(now()))throw missing();
        Instant expires=min(p.uploadDeadline(),p.principal().validUntil());
        checkUpload(p,expires);return add(new Upload(p,expires));
    }
    /** HTTP adapters must provide available chunks, call finish only on EOF,
     * abort on disconnect and supply a nonblocking transport-cancellation hook.
     * A late or absent chunk cannot hold a store lock or an unbounded byte lease. */
    public UploadIngress.Body beginPut(String opaque,MiniSession authenticatedSession,String contentType,Runnable abortTransport) {
        Grant grant=get(opaque);
        if(!(grant instanceof Upload u)||!u.permit().principal().session().equals(authenticatedSession))throw missing();
        checkUpload(u.permit(),u.expires());
        String expected=switch(u.permit().declaration().mime()){
            case JPEG->"image/jpeg";case PNG->"image/png";case WEBP->"image/webp";
        };
        if(!expected.equals(contentType))throw invalid();
        return ingress.begin(u.permit().declaration().size(),abortTransport,bytes->{
            checkUpload(u.permit(),u.expires());
            store.putDraftBytes(u.permit().key(),u.permit().declaration(),bytes);
            checkUpload(u.permit(),u.expires());
        });
    }
    /** Physical evidence only. The real SQL completion transaction still must recheck authority. */
    public Sealed seal(MiniSession session,String mediaId) {
        UploadPermit p=findUpload(session,mediaId);
        if(!session.equals(p.principal().session())||!mediaId.equals(p.mediaId())||p.issuedAt().isAfter(now()))throw missing();
        Instant expiry=min(p.uploadDeadline(),p.principal().validUntil());
        checkUpload(p,expiry);
        Sealed evidence=store.seal(p.key(),p.declaration());
        checkUpload(p,expiry);
        return evidence;
    }
    public Ticket issueDownload(MiniSession session,String mediaId) {
        DownloadPermit p=findDownload(session,mediaId);
        if(!session.equals(p.principal().session())||!mediaId.equals(p.mediaId()))throw missing();
        Instant expiry=min(now().plus(DOWNLOAD),p.principal().validUntil());
        checkDownload(p,expiry);return add(new Download(p,expiry));
    }
    private MaterialPermit findMaterial(Session session,MaterialTarget target,String mediaId){
        if(session==null||target==null||!id(mediaId)
                ||(target.view()==View.PLATFORM_REVIEW)!=(session instanceof AdminSession))throw missing();
        try{
            MaterialPermit p=authority.currentMaterial(session,target,mediaId).orElseThrow(PrivateFilesystemStore::missing);
            if(!session.equals(p.principal().session())||!target.equals(p.selectedSlot())||!mediaId.equals(p.selectedMediaId()))throw missing();
            return p;
        }catch(Rejected e){throw e;}catch(RuntimeException e){throw unavailable();}
    }
    private void checkMaterial(MaterialPermit p,Instant expiry){
        fresh(now(),expiry);fresh(now(),p.principal().validUntil());
        if(!p.equals(findMaterial(p.principal().session(),p.selectedSlot(),p.selectedMediaId())))throw missing();
        fresh(now(),expiry);
    }
    public Ticket issueMaterial(Session session,MaterialTarget target,String mediaId){
        MaterialPermit p=findMaterial(session,target,mediaId);
        Instant expiry=min(now().plus(DOWNLOAD),p.principal().validUntil());
        checkMaterial(p,expiry);return add(new Material(p,expiry));
    }
    public Bytes read(String opaque,Session authenticatedSession) {
        Grant grant=get(opaque);
        if(grant instanceof Material m){
            if(!m.permit().principal().session().equals(authenticatedSession))throw missing();
            checkMaterial(m.permit(),m.expires());
            byte[] bytes=store.readSealed(m.permit().object());
            checkMaterial(m.permit(),m.expires());
            return new Bytes(bytes,m.permit().object().mime());
        }
        if(!(grant instanceof Download d)||!d.permit().principal().session().equals(authenticatedSession))throw missing();
        checkDownload(d.permit(),d.expires());
        byte[] bytes=store.readSealed(d.permit().object());
        // Verify again immediately before returning first-byte evidence. The HTTP
        // integration must not emit headers/body or cache this result before this check.
        checkDownload(d.permit(),d.expires());
        return new Bytes(bytes,d.permit().object().mime());
    }
}
