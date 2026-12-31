package com.newpet.auth;

import com.newpet.core.*;
import com.newpet.media.*;
import com.newpet.media.localpilot.*;
import com.newpet.media.localpilot.PrivateFilesystemStore.*;
import com.newpet.media.localpilot.PrivateMediaGateway.*;
import com.newpet.web.RequestIdFilter;
import jakarta.servlet.*;
import jakarta.servlet.http.*;
import java.io.*;
import java.net.URI;
import java.nio.ByteBuffer;

import java.security.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;


import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.*;
import static com.newpet.core.Data.map;

/** Shared HTTP transport. A bean is registered only by an explicitly configured controller.
 * The caller cannot choose the origin, backing directories, scanner or scope inputs. */
abstract class MediaHttpEndpoints {
    record Runtime(SqlMediaAuthority db,PrivateFilesystemStore fs,URI origin,java.util.function.BooleanSupplier av){}
    @FunctionalInterface interface Init { Runtime open() throws Exception; }
    private static final org.slf4j.Logger LOG=org.slf4j.LoggerFactory.getLogger(MediaHttpEndpoints.class);
    private final Sessions sessions; final String prefix; private final Init init;
    private volatile Runtime active; private volatile long retryAt; private final AtomicBoolean starting=new AtomicBoolean(), down=new AtomicBoolean();
    Runtime runtime(){
        var m=active;if(m!=null)return m;
        long wait=retryAt;
        if(wait!=0 && System.nanoTime()-wait<0 || !starting.compareAndSet(false,true))throw Fault.unavailable();
        try{if(active==null)active=init.open();return active;}
        catch(Exception ex){retryAt=System.nanoTime()+5_000_000_000L;degraded("initialization");throw Fault.unavailable();}
        finally{starting.set(false);}
    }
    private void degraded(String stage){if(down.compareAndSet(false,true))LOG.warn("PRIVATE_MEDIA_UNAVAILABLE: {}. Ordinary business remains enabled.",stage);}
    SqlMediaAuthority bridge(){return runtime().db();}
    void readyIo(){var m=runtime();try{m.fs().requireAvailable();if(!m.av().getAsBoolean())throw Fault.unavailable();}
        catch(RuntimeException e){degraded("storage or scanner");throw Fault.unavailable();}
        if(down.compareAndSet(true,false))LOG.info("PRIVATE_MEDIA_READY: private storage and scanner available.");}

    final Clock clock=Clock.systemUTC(); final SecureRandom random=new SecureRandom();
    private static final com.fasterxml.jackson.databind.ObjectReader PROOF_JSON=new com.fasterxml.jackson.databind.ObjectMapper().reader().with(com.fasterxml.jackson.databind.DeserializationFeature.FAIL_ON_TRAILING_TOKENS).with(com.fasterxml.jackson.core.JsonParser.Feature.STRICT_DUPLICATE_DETECTION);
    private record Lease(MiniSession ref,String method,Instant end,String id){}
    private record Proof(String ticket,Lease lease,Instant end){}
    final Map<String,Lease> tickets=new HashMap<>();final Map<String,Proof> proofs=new HashMap<>();
    MediaHttpEndpoints(Data db,Writes w,Sessions s,Secrets secrets,PlatformTransactionManager tm,PrivateFilesystemStore fs,String policy,URI origin,String prefix) {
        this(s,prefix,()->new Runtime(new SqlMediaAuthority(db,w,secrets,tm,fs,policy,Set.of(),Instant.EPOCH,Instant.parse("2999-01-01T00:00:00Z")),fs,origin,()->true));
    }
    MediaHttpEndpoints(Sessions sessions,String prefix,Init init){this.sessions=sessions;this.prefix=prefix;this.init=init;}
    static String one(HttpServletRequest req,String n){var v=Collections.list(req.getHeaders(n));if(v.size()>1)throw Fault.bad();return v.isEmpty()?null:v.getFirst();}
    static void clean(HttpServletRequest req){if(req.getQueryString()!=null)throw Fault.bad();}
    static void empty(HttpServletRequest r)throws IOException{clean(r);if(r.getInputStream().read()!=-1)throw Fault.bad();}
    SqlMediaAuthority.Who who(HttpServletRequest r){clean(r);String auth=one(r,"Authorization");var a=sessions.require(auth,one(r,"X-Miniapp-Client"),null,Sessions.Lock.NO_RENEWAL);return new SqlMediaAuthority.Who(a,new MiniSession(HexFormat.of().formatHex(Secrets.digest(auth.substring(7)))));}
    static ResponseEntity<?> reply(HttpServletRequest r,int code,Object data){
        return ResponseEntity.status(code).cacheControl(CacheControl.noStore()).body(map("data",data,"request_id",RequestIdFilter.requestId(r)));
    }
    private synchronized void prune(){var now=clock.instant();tickets.entrySet().removeIf(e->!now.isBefore(e.getValue().end));proofs.entrySet().removeIf(e->!now.isBefore(e.getValue().end));}
    private synchronized URI remember(Ticket tick,MiniSession s,String verb,String id){
        prune();if(tickets.size()>=4096)throw Fault.unavailable();
        tickets.put(tick.value(),new Lease(s,verb,tick.expiresAt(),id));
        return runtime().origin().resolve(prefix+"/bytes/"+tick.value());
    }
    private SqlMediaAuthority.Flow flow(HttpServletRequest r){
        String path=r.getRequestURI();
        if(path.startsWith(prefix+"/registration/"))return SqlMediaAuthority.Flow.FIRST_STORE;
        if(path.startsWith(prefix+"/owner-materials/"))return SqlMediaAuthority.Flow.OWNER_MATERIAL;
        return SqlMediaAuthority.Flow.SERVICE;
    }
    @PostMapping(value={"/media/upload-intents","/media/private/registration/upload-intents","/media/private/owner-materials/upload-intents"},consumes="application/json")
    public ResponseEntity<?> intent(HttpServletRequest r)throws IOException{
        var who=who(r); var in=MediaIntentInput.parse(r.getInputStream().readNBytes(MediaIntentInput.MAX_JSON_BYTES+1));
        readyIo();var id=bridge().reserve(who,in,one(r,"Idempotency-Key"),RequestIdFilter.requestId(r),flow(r));
        var tick=bridge().gw.issueUpload(who.ref(),id);return reply(r,201,map("media_id",id,"upload_url",remember(tick,who.ref(),"PUT",id).toASCIIString(),"expires_at",tick.expiresAt().toString()));
    }
    @PostMapping(value={"/media/{id}/complete","/media/private/registration/{id}/complete","/media/private/owner-materials/{id}/complete"})
    public ResponseEntity<?> complete(@PathVariable String id,HttpServletRequest r)throws IOException{
        var who=who(r);empty(r); bridge().complete(who,id,one(r,"Idempotency-Key"),RequestIdFilter.requestId(r),flow(r));
        return reply(r,200,map("acknowledged",true));
    }
    @GetMapping("/media/{id}/download") public ResponseEntity<?> download(@PathVariable String id,HttpServletRequest r)throws IOException{
        if(!r.getMethod().equals("GET"))throw Fault.missing();var who=who(r);empty(r);
        var tick=bridge().gw.issueDownload(who.ref(),id);readyIo();return reply(r,200,map("download_url",remember(tick,who.ref(),"GET",id).toASCIIString(),"expires_at",tick.expiresAt().toString()));
    }
    @PostMapping(value="/media/private/proof",consumes="application/json")
    public ResponseEntity<?> proof(HttpServletRequest r)throws IOException{
        var who=who(r);byte[] b=r.getInputStream().readNBytes(257);if(b.length>256)throw Fault.bad();
        com.fasterxml.jackson.databind.JsonNode j;try{j=PROOF_JSON.readTree(b);}catch(com.fasterxml.jackson.core.JacksonException ex){throw Fault.bad();}
        if(j==null||!j.isObject())throw Fault.bad();
        Data.fields(j,"ticket","method");String key=Data.text(j,"ticket",43),method=Data.text(j,"method",3);
        if(!key.matches("[a-zA-Z0-9_-]{43}")||!Set.of("PUT","GET").contains(method))throw Fault.bad();
        synchronized(this){
            prune();var lease=tickets.get(key);
            if(lease==null||!who.ref().equals(lease.ref())||!method.equals(lease.method()))throw Fault.missing();
            if(proofs.size()>=4096)throw Fault.unavailable();
            byte[] randomBytes=new byte[32];random.nextBytes(randomBytes);String proof=Base64.getUrlEncoder().withoutPadding().encodeToString(randomBytes);
            Instant end=clock.instant().plusSeconds(30);if(lease.end().isBefore(end))end=lease.end();
            if(proofs.putIfAbsent(proof,new Proof(key,lease,end))!=null)throw Fault.unavailable();return reply(r,200,map("proof",proof,"expires_at",end.toString()));
        }
    }
    private synchronized Lease consume(HttpServletRequest r,String key,String method){
        clean(r);
        if(one(r,"Authorization")!=null||one(r,"Cookie")!=null||one(r,"X-Miniapp-Client")!=null||!key.matches("[a-zA-Z0-9_-]{43}"))throw Fault.missing();
        String v=one(r,"X-NewPet-Media-Proof");if(v==null||!v.matches("[a-zA-Z0-9_-]{43}"))throw Fault.missing();
        prune();var proof=proofs.get(v);if(proof==null||!key.equals(proof.ticket())||!method.equals(proof.lease().method())||!proof.lease().equals(tickets.get(key)))throw Fault.missing();
        proofs.remove(v);return proof.lease();
    }
    @GetMapping("/media/private/bytes/{key}") public ResponseEntity<byte[]> bytes(@PathVariable String key,HttpServletRequest r)throws IOException{
        if(!r.getMethod().equals("GET"))throw Fault.missing();empty(r);var lease=consume(r,key,"GET");
        readyIo();var b=bridge().gw.read(key,lease.ref());return ResponseEntity.ok().cacheControl(CacheControl.noStore()).header("X-Content-Type-Options","nosniff")
             .contentType(MediaType.parseMediaType(SqlMediaAuthority.mime(b.mime()))).body(b.data());
    }
    static int status(Rejected e){return switch(e.reason()){case INVALID->422;case NOT_FOUND_OR_UNAUTHORIZED->404;case CONFLICT->409;case UNAVAILABLE->503;};}
    @ExceptionHandler(Rejected.class) public ResponseEntity<?> rejected(Rejected e,HttpServletRequest r){
        int s=status(e);return ResponseEntity.status(s).cacheControl(CacheControl.noStore()).contentType(MediaType.APPLICATION_PROBLEM_JSON)
          .body(map("type","about:blank","status",s,"title",HttpStatus.valueOf(s).getReasonPhrase(),"code",switch(s){case 422->"BUSINESS_RULE_VIOLATION";case 404->"NOT_FOUND";case 409->"STATE_CONFLICT";default->"DEPENDENCY_UNAVAILABLE";},
          "request_id",RequestIdFilter.requestId(r)));
    }
    @PutMapping("/media/private/bytes/{key}") public void put(@PathVariable String key,HttpServletRequest r,HttpServletResponse resp)throws IOException{
        var lease=consume(r,key,"PUT");readyIo();String mime=one(r,"Content-Type");
        ServletInputStream input=r.getInputStream();AsyncContext async=r.startAsync();async.setTimeout(17500);AtomicBoolean ended=new AtomicBoolean();
        java.util.function.IntConsumer end=(code)->{
            if(ended.compareAndSet(false,true))try{resp.setStatus(code);resp.setHeader("Cache-Control","no-store");if(code!=204)resp.setHeader("Connection","close");}
                               finally{async.complete();}
        };
        final UploadIngress.Body body;
        try{body=bridge().gw.beginPut(key,lease.ref(),mime,()->end.accept(503));}
        catch(Rejected ex){end.accept(status(ex));return;}
        async.addListener(new AsyncListener(){
            public void onComplete(AsyncEvent e){body.close();}
            public void onTimeout(AsyncEvent e){body.close();end.accept(503);}
            public void onError(AsyncEvent e){body.close();end.accept(503);}
            public void onStartAsync(AsyncEvent e){}
        });
        input.setReadListener(new ReadListener(){
            private final byte[] buf=new byte[8192];
            public void onDataAvailable(){
                try{while(input.isReady()&&!input.isFinished()){int n=input.read(buf);if(n<=0)return;body.accept(ByteBuffer.wrap(buf,0,n));}}
                catch(Rejected e){body.close();end.accept(status(e));}
                catch(IOException|RuntimeException e){body.close();end.accept(503);}
            }
            public void onAllDataRead(){if(ended.get())return;try{body.finish();end.accept(204);}
                catch(Rejected e){end.accept(status(e));}catch(RuntimeException e){end.accept(503);}finally{body.close();}}
            public void onError(Throwable e){body.close();end.accept(503);}
        });
    }
}
