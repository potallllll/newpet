package com.newpet.media.localpilot;

import com.fasterxml.jackson.databind.*;
import com.newpet.media.MediaIntentInput;
import com.newpet.media.localpilot.PrivateFilesystemStore.*;
import jdk.net.ExtendedSocketOptions;
import java.io.*;
import java.net.*;
import java.nio.channels.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.PosixFileAttributes;
import java.security.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;

/** A single protected, systemd-managed clamd; no TCP, shell fallback or in-JVM second engine.
 * The provisioner must verify vendor signatures plus the immutable daemon, libraries, config
 * and official databases before starting its dedicated service; this adapter additionally
 * binds the trusted manifest, peer identity, exact live generation and daily freshness. */
public final class UnixClamdGeneration implements ContentScanner {
    private static final ScheduledThreadPoolExecutor DEADLINE=new ScheduledThreadPoolExecutor(1,
            Thread.ofPlatform().daemon().name("media-scanner-deadlines").factory());
    static {DEADLINE.setRemoveOnCancelPolicy(true);}
    private final Path socket; private final String user,group,version,policy;
    private final Instant built; private final Semaphore permits=new Semaphore(2);
    private static final Set<String> FIELDS=Set.of("schema","engine","daily_serial","daily_built_at","version_reply","socket","peer_user",
            "socket_group","clamd_sha256","libclamav_sha256","main_sha256","daily_sha256","bytecode_sha256","config_sha256","runtime_lock_file","runtime_lock_sha256");
    public UnixClamdGeneration(Path manifest,String sha)throws IOException {
        if(sha==null||!sha.matches("[a-f0-9]{64}")||!trustedPath(manifest,true,"root"))throw new IOException("Untrusted scanner manifest");
        byte[] raw;try(var in=Files.newInputStream(manifest,LinkOption.NOFOLLOW_LINKS)){raw=in.readNBytes(16385);}
        if(raw.length>16384||!sha256(raw).equals(sha))throw new IOException("Scanner manifest mismatch");
        var mapper=new ObjectMapper().enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
                .enable(com.fasterxml.jackson.core.JsonParser.Feature.STRICT_DUPLICATE_DETECTION);
        JsonNode m=mapper.readTree(raw);
        if(m==null||!m.isObject()||m.size()!=FIELDS.size()||!FIELDS.stream().allMatch(m::hasNonNull))throw new IOException("Invalid scanner manifest");
        for(var key:FIELDS)if(key.endsWith("_sha256")&&!value(m,key).matches("[a-f0-9]{64}"))throw new IOException("Invalid generation digest");
        Path lock=Path.of(value(m,"runtime_lock_file"));if(!trustedPath(lock,true,"root"))throw new IOException("Untrusted scanner runtime lock");
        byte[] runtime;try(var in=Files.newInputStream(lock,LinkOption.NOFOLLOW_LINKS)){runtime=in.readNBytes(524289);}
        if(runtime.length>524288||!sha256(runtime).equals(value(m,"runtime_lock_sha256")))throw new IOException("Runtime lock mismatch");
        var lockJson=mapper.readTree(runtime);
        if(lockJson==null||!"newpet-av-runtime-lock/v1".equals(lockJson.path("schema").textValue())||
          !"1.4.7".equals(lockJson.path("engine").textValue())||!"amd64".equals(lockJson.path("architecture").textValue()))
            throw new IOException("Unsupported scanner runtime lock");
        String serial=value(m,"daily_serial");version=value(m,"version_reply");user=value(m,"peer_user");group=value(m,"socket_group");
        if(!"newpet-clamd-1".equals(value(m,"schema"))||!"1.4.7".equals(value(m,"engine"))||!serial.matches("[1-9][0-9]{0,8}")||
          !version.matches("ClamAV 1[.]4[.]7/"+serial+"/[A-Za-z0-9 :+-]{8,64}")||!user.matches("[a-z_][a-z0-9_-]{0,31}")||"root".equals(user)||
          !group.matches("[a-z_][a-z0-9_-]{0,31}"))throw new IOException("Unsupported scanner generation");
        socket=Path.of(value(m,"socket")); built=Instant.parse(value(m,"daily_built_at"));policy="clamav:g1:"+sha;
        if(!socket.isAbsolute()||!socket.normalize().equals(socket)||!socket.startsWith("/run/"))throw new IOException("Invalid scanner socket");
    }
    private static String value(JsonNode m,String key)throws IOException{if(!m.get(key).isTextual())throw new IOException("Invalid manifest field");return m.get(key).textValue();}
    private static String sha256(byte[] b){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(b));}catch(NoSuchAlgorithmException e){throw new AssertionError(e);}}
    private static boolean trustedPath(Path p,boolean file,String owner)throws IOException{
        if(p==null||!p.isAbsolute()||!p.normalize().equals(p)||!p.toRealPath().equals(p)
           ||(file?!Files.isRegularFile(p,LinkOption.NOFOLLOW_LINKS):!Files.isDirectory(p,LinkOption.NOFOLLOW_LINKS)))return false;
        for(Path a=p;a!=null;a=a.getParent()){
            var u=Files.getOwner(a,LinkOption.NOFOLLOW_LINKS).getName();
            if(!"root".equals(u)&&!owner.equals(u)||(((Number)Files.getAttribute(a,"unix:mode",LinkOption.NOFOLLOW_LINKS)).intValue()&0022)!=0)return false;
        }
        return true;
    }
    public String policy(){return policy;}
    public Instant builtAt(){return built;}
    public Instant expiresAt(){return built.plusSeconds(3L*86400+1);}
    private boolean fresh(){var now=Instant.now();return !now.isBefore(built)&&now.isBefore(expiresAt());}
    private static String reply(InputStream in)throws IOException{
        var bytes=new ByteArrayOutputStream(96);for(int n=0;n<256;n++){int c=in.read();if(c==0)return bytes.toString(StandardCharsets.US_ASCII);
            if(c<32||c>126)throw new IOException("Invalid scanner reply");bytes.write(c);}throw new IOException("Oversize scanner reply");
    }
    private static void command(OutputStream out,String cmd)throws IOException{out.write(('z'+cmd+'\0').getBytes(StandardCharsets.US_ASCII));out.flush();}
    private void connect(SocketChannel sc)throws IOException{
                // Socket chmod may allow the API group to connect; only root or the dedicated daemon may replace its directory entry.
                if(!trustedPath(socket.getParent(),false,user)||!socket.toRealPath().equals(socket))throw new IOException("Unavailable private scanner");
                var attr=Files.readAttributes(socket,PosixFileAttributes.class,LinkOption.NOFOLLOW_LINKS);
                int mode=((Number)Files.getAttribute(socket,"unix:mode",LinkOption.NOFOLLOW_LINKS)).intValue();
                if(!user.equals(attr.owner().getName())||(mode&0170000)!=0140000||(mode&0777)!=0660||!attr.group().getName().equals(group))throw new IOException("Unavailable private scanner");
                sc.connect(UnixDomainSocketAddress.of(socket));if(!sc.getOption(ExtendedSocketOptions.SO_PEERCRED).user().getName().equals(user))throw new IOException("Unavailable private scanner");
    }
    /** No file bytes are sent for a health probe. Bounded together with real scans. */
    public boolean available(){
        if(!fresh()||!permits.tryAcquire())return false;
        try(var sc=SocketChannel.open(StandardProtocolFamily.UNIX)){
            var timer=DEADLINE.schedule(()->{try{sc.close();}catch(IOException ignored){}},2,TimeUnit.SECONDS);
            try{connect(sc);command(Channels.newOutputStream(sc),"VERSION");return version.equals(reply(Channels.newInputStream(sc)))&&fresh();}
            finally{timer.cancel(false);}
        }catch(IOException|RuntimeException e){return false;}finally{permits.release();}
    }
    @Override public ScanVerdict scan(InputStream exact,MediaIntentInput input) {
        if(input==null||exact==null||input.size()<1||input.size()>10*1024*1024||!fresh()||!permits.tryAcquire())return ScanVerdict.UNAVAILABLE;
        try(var sc=SocketChannel.open(StandardProtocolFamily.UNIX)){
            var timer=DEADLINE.schedule(()->{try{sc.close();}catch(IOException ignored){}},12,TimeUnit.SECONDS);
            try{
                connect(sc);
                var out=new DataOutputStream(new BufferedOutputStream(Channels.newOutputStream(sc)));var in=Channels.newInputStream(sc);
                command(out,"IDSESSION");command(out,"VERSION");if(!reply(in).equals("1: "+version))return ScanVerdict.UNAVAILABLE;
                command(out,"INSTREAM");byte[] buf=new byte[16384];int left=input.size();
                while(left>0){int n=exact.read(buf,0,Math.min(left,buf.length));if(n<=0)return ScanVerdict.UNAVAILABLE;
                    out.writeInt(n);out.write(buf,0,n);left-=n;}
                if(exact.read()!=-1)return ScanVerdict.UNAVAILABLE;out.writeInt(0);out.flush();String result=reply(in);
                command(out,"VERSION");if(!reply(in).equals("3: "+version)||!fresh())return ScanVerdict.UNAVAILABLE;
                command(out,"END");if(result.equals("2: stream: OK"))return ScanVerdict.CLEAN;
                return result.startsWith("2: stream: ")&&result.endsWith(" FOUND")?ScanVerdict.REJECTED:ScanVerdict.UNAVAILABLE;
            }finally{timer.cancel(false);}
        }catch(IOException|RuntimeException e){return ScanVerdict.UNAVAILABLE;}finally{permits.release();}
    }
}
