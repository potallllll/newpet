package com.newpet.coupon;

import com.newpet.NewPetApplication;
import com.newpet.auth.SyntheticAuthGuard;
import com.newpet.core.Fault;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicReference;
import javax.crypto.*;
import javax.crypto.spec.*;
import org.springframework.boot.SpringApplication;
import org.springframework.context.support.GenericApplicationContext;

/** ONLY a test-classes bootstrap. No new HTTP routes or usable production key implementation. */
final class InviteCrossProcessFixture {
    private static final int MAX=8192;
    static final String MARK="NEWPET-DISPOSABLE-VAULT-v12", PATH="/only-fixture/ops";
    static final SecureRandom RNG=new SecureRandom();
    static final byte[] NO_VERSION="authoritative-version-absent".getBytes(StandardCharsets.US_ASCII);
    static byte[] fresh(int n){var b=new byte[n];RNG.nextBytes(b);return b;}
    static int port() {
        int p=Integer.parseInt(Objects.requireNonNull(System.getenv("NEWPET_FIXTURE_VAULT_PORT")));
        if(p<1024||p>65535)throw new IllegalArgumentException("Fixture port invalid");
        return p;
    }
    static String token() {
        String t=Objects.requireNonNull(System.getenv("NEWPET_FIXTURE_VAULT_TOKEN"));
        if(!t.matches("[0-9a-f]{64}"))throw new IllegalArgumentException("Fixture token invalid");
        return t;
    }
    static byte[] hmac(byte[] key,String claim)throws GeneralSecurityException{
        var mac=Mac.getInstance("HmacSHA256");mac.init(new SecretKeySpec(key,"HmacSHA256"));
        return mac.doFinal(claim.getBytes(StandardCharsets.UTF_8));
    }
    static byte[] aes(int mode,byte[] key,byte[] iv,byte[] src,String aad)throws GeneralSecurityException{
        var c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(mode,new SecretKeySpec(key,"AES"),new GCMParameterSpec(128,iv));
        c.updateAAD(aad.getBytes(StandardCharsets.UTF_8));return c.doFinal(src);
    }
    static void field(DataOutputStream d,byte[] b)throws IOException{d.writeInt(b.length);d.write(b);}
    static byte[] field(DataInputStream d,int n)throws IOException{
        if(d.readInt()!=n)throw new IOException("Fixture response size");var b=d.readNBytes(n);
        if(b.length!=n)throw new EOFException();return b;
    }
    static void exactEnd(InputStream d)throws IOException{if(d.read()!=-1)throw new IOException("Fixture trailing data");}
    static byte[] label(String s){return s.getBytes(StandardCharsets.US_ASCII);}
    @FunctionalInterface private interface Write {void write(DataOutputStream d)throws IOException;}
    private record Reply(boolean absent,DataInputStream data) {}
    static final class SharedTokens implements InviteTokens {
        private final URL uri;
        private final String auth;
        SharedTokens() {
            try{uri=URI.create("http://127.0.0.1:"+port()+PATH).toURL();auth=token();}
            catch(MalformedURLException e){throw new IllegalStateException("Fixture endpoint invalid");}
        }
        private Reply call(String op,Write payload) {
            HttpURLConnection c=null;
            try {
                var body=new ByteArrayOutputStream();
                try(var b=new DataOutputStream(body)){b.writeUTF(op);payload.write(b);}
                if(body.size()>MAX)throw new IOException("Fixture payload too large");
                c=(HttpURLConnection)uri.openConnection(Proxy.NO_PROXY);
                c.setConnectTimeout(700);c.setReadTimeout(7500);c.setInstanceFollowRedirects(false);
                c.setRequestMethod("POST");c.setDoOutput(true);
                c.setFixedLengthStreamingMode(body.size());c.setRequestProperty("X-Vault-Fixture",auth);
                try(var out=c.getOutputStream()){body.writeTo(out);}
                int status=c.getResponseCode();
                if(!MARK.equals(c.getHeaderField("X-Fixture-Reply")))throw Fault.unavailable();
                if(status!=200&&status!=404)throw Fault.unavailable();
                try(var resp=status==200?c.getInputStream():c.getErrorStream()){
                    if(resp==null)throw Fault.unavailable();
                    byte[] bytes=resp.readNBytes(MAX+1);
                    if(bytes.length>MAX)throw Fault.unavailable();
                    if(status==404) {
                        if(!MessageDigest.isEqual(bytes,NO_VERSION))throw Fault.unavailable();
                        return new Reply(true,null);
                    }
                    return new Reply(false,new DataInputStream(new ByteArrayInputStream(bytes)));
                }
            }catch(IOException e){throw Fault.unavailable();}
            finally{if(c!=null)c.disconnect();}
        }
        private static DataInputStream yes(Reply r){if(r.absent())throw Fault.unavailable();return r.data();}
        public String code(){return Base64.getUrlEncoder().withoutPadding().encodeToString(fresh(32));}
        public byte[] digest(String store,String code) {
            try(var d=yes(call("DIGEST",b->{b.writeUTF(store);b.writeUTF(code);}))){
                byte[] x=field(d,32);exactEnd(d);return x;
            }catch(IOException e){throw Fault.unavailable();}
        }
        public IssuedTermsProof signIssuedTerms(String binding) {
            try(var d=yes(call("SIGN",b->b.writeUTF(binding)))){
                String ref=d.readUTF();if(!ref.matches("fixture-v12-proof:[1-9][0-9]?"))throw Fault.unavailable();
                byte[] tag=field(d,32);exactEnd(d);return new IssuedTermsProof(ref,tag);
            }catch(IOException e){throw Fault.unavailable();}
        }
        public boolean verifyIssuedTerms(String ref,String binding,byte[] tag) {
            Reply r=call("VERIFY",b->{b.writeUTF(ref);b.writeUTF(binding);field(b,tag);});
            if(r.absent())return false;
            try(var d=r.data()){boolean x=d.readBoolean();exactEnd(d);return x;}
            catch(IOException e){throw Fault.unavailable();}
        }
        public Seal seal(String code,String aad) {
            byte[] dek=fresh(32),nonce=fresh(12);
            try(var d=yes(call("WRAP",b->{field(b,dek);b.writeUTF(aad);}))){
                String ref=d.readUTF();if(!ref.matches("fixture-v12-wrap:[1-9][0-9]?"))throw Fault.unavailable();
                byte[] wrapped=field(d,60);exactEnd(d);
                return new Seal(label(ref),wrapped,nonce,aes(Cipher.ENCRYPT_MODE,dek,nonce,label(code),aad+"/code"));
            }catch(GeneralSecurityException|IOException e){throw Fault.unavailable();}
            finally{Arrays.fill(dek,(byte)0);}
        }
        public String open(byte[] ref,byte[] wrapped,byte[] nonce,byte[] ciphertext,String aad) {
            if(ref==null||ref.length>192||wrapped==null||wrapped.length!=60
                ||nonce==null||nonce.length!=12||ciphertext==null||ciphertext.length!=59)throw Fault.unavailable();
            byte[] dek=null,plain=null;
            try(var d=yes(call("OPEN",b->{b.writeUTF(new String(ref,StandardCharsets.US_ASCII));field(b,wrapped);b.writeUTF(aad);}))){
                dek=field(d,32);exactEnd(d);
                plain=aes(Cipher.DECRYPT_MODE,dek,nonce,ciphertext,aad+"/code");
                String code=new String(plain,StandardCharsets.US_ASCII);
                if(!code.matches("[A-Za-z0-9_-]{43}"))throw Fault.unavailable();
                return code;
            }catch(GeneralSecurityException|IOException e){throw Fault.unavailable();}
            finally{if(dek!=null)Arrays.fill(dek,(byte)0);if(plain!=null)Arrays.fill(plain,(byte)0);}
        }
    }
    public static void main(String[] args) {
        if(args.length!=0)throw new IllegalArgumentException("Fixture accepts no arguments");
        var spring=new SpringApplication(NewPetApplication.class);
        spring.addInitializers(new SyntheticAuthGuard());
        spring.addInitializers(ac->{
            var ctx=(GenericApplicationContext)ac;
            if(InviteCandidateGate.scope(ctx.getEnvironment()).isEmpty())
                throw new IllegalStateException("Missing disposable test-target guard");
            ctx.registerBean("testOnlySharedVault",SharedTokens.class,SharedTokens::new,b->b.setPrimary(true));
        });
        try(var ctx=spring.run()) {
            if(!(ctx.getBean(InviteTokens.class) instanceof SharedTokens))
                throw new IllegalStateException("Shared fixture not active");
            System.out.println("APP_FIXTURE_READY");System.out.flush();
            try {new CountDownLatch(1).await();}
            catch(InterruptedException e){Thread.currentThread().interrupt();}
        }
    }
}

/** Test-only authority with a bounded one-shot test latch; no production operation or data. */
final class InviteSyntheticVault {
    static final Set<String> OPS=Set.of("DIGEST","SIGN","VERIFY","WRAP","OPEN");
    record Ring(int active,byte[] lookup,Map<Integer,byte[]> proof,Map<Integer,byte[]> wrap) {
        static Ring create(){return new Ring(1,InviteCrossProcessFixture.fresh(32),
                Map.of(1,InviteCrossProcessFixture.fresh(32)),Map.of(1,InviteCrossProcessFixture.fresh(32)));}
        Ring rotate(){
            int n=active+1;if(n>9)throw new IllegalStateException("Fixture rotation cap");
            var p=new HashMap<>(proof);var w=new HashMap<>(wrap);
            p.put(n,InviteCrossProcessFixture.fresh(32));w.put(n,InviteCrossProcessFixture.fresh(32));
            return new Ring(n,lookup,Map.copyOf(p),Map.copyOf(w));
        }
        Ring loseOldProof(){
            if(active!=2||!proof.containsKey(1))throw new IllegalStateException("Fixture-only loss scenario");
            var p=new HashMap<>(proof);p.remove(1);return new Ring(2,lookup,Map.copyOf(p),wrap);
        }
    }
    static byte[] decode(String s) {
        var b=Base64.getDecoder().decode(s);if(b.length!=32)throw new IllegalStateException("Fixture key length invalid");return b;
    }
    static Ring load(Path p)throws IOException{
        if(!Files.isRegularFile(p,LinkOption.NOFOLLOW_LINKS))throw new IOException("Fixture state missing");
        var x=new Properties();
        try(var in=Files.newInputStream(p)){x.load(in);}
        int a=Integer.parseInt(x.getProperty("active"));
        if(a<1||a>9)throw new IOException("Fixture state invalid");
        var proof=new HashMap<Integer,byte[]>();var wrap=new HashMap<Integer,byte[]>();
        for(int i=1;i<=a;i++){
            if(x.containsKey("proof."+i))proof.put(i,decode(x.getProperty("proof."+i)));
            wrap.put(i,decode(x.getProperty("wrap."+i)));
        }
        if(!proof.containsKey(a))throw new IOException("Fixture active version absent");
        return new Ring(a,decode(x.getProperty("lookup")),Map.copyOf(proof),Map.copyOf(wrap));
    }
    static void save(Path target,Ring r)throws IOException {
        var x=new Properties();var e=Base64.getEncoder();
        x.put("active",Integer.toString(r.active()));x.put("lookup",e.encodeToString(r.lookup()));
        r.proof().forEach((v,k)->x.put("proof."+v,e.encodeToString(k)));r.wrap().forEach((v,k)->x.put("wrap."+v,e.encodeToString(k)));
        Path tmp=Files.createTempFile(target.getParent(),"owned-v12-key-fixture-",".tmp");
        try{
            try(var out=Files.newOutputStream(tmp)){x.store(out,"NON-PRODUCTION RANDOM TEST MATERIAL");}
            Files.move(tmp,target,StandardCopyOption.REPLACE_EXISTING,StandardCopyOption.ATOMIC_MOVE);
        }finally{Files.deleteIfExists(tmp);}
    }
    private record Hold(String op,CountDownLatch release) {}
    private final AtomicReference<Hold> armed=new AtomicReference<>(), inFlight=new AtomicReference<>();
    private volatile Ring ring;
    private void arm(String op) {
        if(!Set.of("WRAP","VERIFY").contains(op)||inFlight.get()!=null
                ||!armed.compareAndSet(null,new Hold(op,new CountDownLatch(1))))
            throw new IllegalStateException("Unexpected test latch command");
    }
    private void releaseHold() {
        var h=inFlight.get();
        if(h==null)throw new IllegalStateException("No matching in-flight test callback");
        h.release().countDown();
    }
    private void holdIfArmed(String op,Ring snapshot) throws InterruptedException,IOException {
        var h=armed.get();
        if(h==null||!h.op().equals(op)||!armed.compareAndSet(h,null))return;
        if(!inFlight.compareAndSet(null,h))throw new IllegalStateException("Single isolated latch per run");
        try {
            System.out.println("VAULT_FIXTURE_HELD "+op+" "+snapshot.active());
            System.out.flush();
            if(!h.release().await(6,TimeUnit.SECONDS))throw new IOException("Controlled fixture callback timed out");
        }finally{inFlight.compareAndSet(h,null);}
    }
    private final ConcurrentMap<String,String> faults=new ConcurrentHashMap<>();
    private final String token;
    InviteSyntheticVault(Ring ring,String token){this.ring=ring;this.token=token;}
    private static byte[] key(Map<Integer,byte[]> keys,String ref,String kind){
        String prefix="fixture-v12-"+kind+":";
        if(!ref.startsWith(prefix)||!ref.substring(prefix.length()).matches("[1-9]"))return null;
        return keys.get(Integer.parseInt(ref.substring(prefix.length())));
    }
    void handle(HttpExchange x){
        try(x) {
            String provided=x.getRequestHeaders().getFirst("X-Vault-Fixture");
            if(provided==null||!MessageDigest.isEqual(InviteCrossProcessFixture.label(provided),InviteCrossProcessFixture.label(token))
                    ||!x.getRequestURI().getRawPath().equals(InviteCrossProcessFixture.PATH)
                    ||x.getRequestURI().getRawQuery()!=null||!"POST".equals(x.getRequestMethod())) {
                x.sendResponseHeaders(403,-1);return;
            }
            try(var request=x.getRequestBody()){
                byte[] buf=request.readNBytes(8193);if(buf.length>8192){x.sendResponseHeaders(400,-1);return;}
                try(var inp=new DataInputStream(new ByteArrayInputStream(buf))){
                    String op=inp.readUTF();if(!OPS.contains(op)){x.sendResponseHeaders(400,-1);return;}
                    String fault=faults.get(op);
                    if("TIMEOUT".equals(fault)){Thread.sleep(9000);return;}
                    if("DENIED".equals(fault)){reply(x,403,"denied-at-fixture".getBytes(StandardCharsets.US_ASCII));return;}
                    if("AMBIGUOUS".equals(fault)){reply(x,404,"not-authoritative".getBytes(StandardCharsets.US_ASCII));return;}
                    try{
                        Ring observed=ring;
                        holdIfArmed(op,observed);
                        byte[] payload=execute(op,inp,observed);
                        if(payload==null)reply(x,404,InviteCrossProcessFixture.NO_VERSION);
                        else reply(x,200,payload);
                    }finally{Arrays.fill(buf,(byte)0);}
                }
            }
        }catch(IOException|GeneralSecurityException e){
            // A transaction-facing transport fault must not log any fixture credentials or payload.
        }catch(InterruptedException e){Thread.currentThread().interrupt();}
    }
    private static void reply(HttpExchange x,int status,byte[] b)throws IOException {
        x.getResponseHeaders().set("X-Fixture-Reply",InviteCrossProcessFixture.MARK);
        x.sendResponseHeaders(status,b.length);try(var out=x.getResponseBody()){out.write(b);}finally{
            if(b!=InviteCrossProcessFixture.NO_VERSION)Arrays.fill(b,(byte)0);
        }
    }
    private static byte[] execute(String op,DataInputStream d,Ring r)throws IOException,GeneralSecurityException {
        var bytes=new ByteArrayOutputStream();
        try(var o=new DataOutputStream(bytes)) {
            switch(op) {
                case "DIGEST" -> {
                    String shop=d.readUTF(),code=d.readUTF();
                    InviteCrossProcessFixture.exactEnd(d);
                    InviteCrossProcessFixture.field(o,InviteCrossProcessFixture.hmac(r.lookup(),"ordinary-invite-v05\0"+shop+"\0"+code));
                }
                case "SIGN" -> {
                    String binding=d.readUTF(),ref="fixture-v12-proof:"+r.active();InviteCrossProcessFixture.exactEnd(d);
                    o.writeUTF(ref);InviteCrossProcessFixture.field(o,InviteCrossProcessFixture.hmac(r.proof().get(r.active()),
                            "newpet-ordinary-issued-proof-v1\0"+ref+"\0"+binding));
                }
                case "VERIFY" -> {
                    String ref=d.readUTF(),binding=d.readUTF();byte[] tag=InviteCrossProcessFixture.field(d,32);
                    InviteCrossProcessFixture.exactEnd(d);byte[] k=key(r.proof(),ref,"proof");if(k==null)return null;
                    byte[] actual=InviteCrossProcessFixture.hmac(k,"newpet-ordinary-issued-proof-v1\0"+ref+"\0"+binding);
                    try{o.writeBoolean(MessageDigest.isEqual(actual,tag));}finally{Arrays.fill(actual,(byte)0);}
                }
                case "WRAP" -> {
                    byte[] dek=InviteCrossProcessFixture.field(d,32);String aad=d.readUTF();InviteCrossProcessFixture.exactEnd(d);
                    String ref="fixture-v12-wrap:"+r.active();byte[] iv=InviteCrossProcessFixture.fresh(12);
                    try{
                        byte[] enc=InviteCrossProcessFixture.aes(Cipher.ENCRYPT_MODE,r.wrap().get(r.active()),iv,dek,aad+"/wrap/"+ref);
                        byte[] blob=Arrays.copyOf(iv,60);System.arraycopy(enc,0,blob,12,enc.length);
                        o.writeUTF(ref);InviteCrossProcessFixture.field(o,blob);
                    }finally{Arrays.fill(dek,(byte)0);}
                }
                case "OPEN" -> {
                    String ref=d.readUTF();byte[] blob=InviteCrossProcessFixture.field(d,60);String aad=d.readUTF();
                    InviteCrossProcessFixture.exactEnd(d);byte[] k=key(r.wrap(),ref,"wrap");if(k==null)return null;
                    byte[] dek=InviteCrossProcessFixture.aes(Cipher.DECRYPT_MODE,k,Arrays.copyOf(blob,12),
                            Arrays.copyOfRange(blob,12,blob.length),aad+"/wrap/"+ref);
                    try{InviteCrossProcessFixture.field(o,dek);}finally{Arrays.fill(dek,(byte)0);}
                }
                default -> throw new IOException("Unknown fixture operation");
            }
        }
        return bytes.toByteArray();
    }
    public static void main(String[] args)throws Exception{
        if(args.length!=1||!Set.of("create","resume").contains(args[0]))throw new IllegalArgumentException("No external fixture arguments");
        Path scratch=Path.of("").toAbsolutePath().toRealPath();
        if(!scratch.getFileName().toString().startsWith("synthetic-run-")||!Files.isDirectory(scratch.resolve("db")))
            throw new IllegalStateException("Provider requires owned test directory");
        Path state=scratch.resolve("only-synthetic-v12-ring.properties");
        boolean create="create".equals(args[0]);
        Ring r;
        if(create){if(Files.exists(state,LinkOption.NOFOLLOW_LINKS))throw new IllegalStateException("Will not overwrite state");r=Ring.create();save(state,r);}
        else r=load(state);
        var sim=new InviteSyntheticVault(r,InviteCrossProcessFixture.token());
        var address=new InetSocketAddress(InetAddress.getByAddress(new byte[]{127,0,0,1}),InviteCrossProcessFixture.port());
        var srv=HttpServer.create(address,12);var pool=Executors.newFixedThreadPool(4);
        srv.setExecutor(pool);srv.createContext(InviteCrossProcessFixture.PATH,sim::handle);
        try(var in=new BufferedReader(new InputStreamReader(System.in,StandardCharsets.US_ASCII))) {
            srv.start();ack("READY");
            for(String command;(command=in.readLine())!=null;){
                if("STOP".equals(command)){ack("STOP");break;}
                if(command.startsWith("HOLD_ONCE ")) {
                    sim.arm(command.substring("HOLD_ONCE ".length()));
                } else if("RELEASE_HELD".equals(command)) {
                    sim.releaseHold();
                } else if("ROTATE".equals(command)||"LOSE_OLD_PROOF".equals(command)){
                    Ring next="ROTATE".equals(command)?sim.ring.rotate():sim.ring.loseOldProof();
                    save(state,next);sim.ring=next;
                }else{
                    var pair=command.split(" ");
                    if(pair.length!=2||!OPS.contains(pair[0])||!Set.of("UP","TIMEOUT","DENIED","AMBIGUOUS").contains(pair[1]))throw new IllegalArgumentException("Unsupported fixture command");
                    if("UP".equals(pair[1]))sim.faults.remove(pair[0]);else sim.faults.put(pair[0],pair[1]);
                }
                ack(command);
            }
        }finally{srv.stop(0);pool.shutdownNow();}
    }
    static void ack(String s){System.out.println("VAULT_FIXTURE_OK "+s);System.out.flush();}
}