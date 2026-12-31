package com.newpet.media.localpilot;

import com.newpet.media.MediaIntentInput;
import javax.imageio.ImageIO;
import javax.imageio.ImageReader;
import javax.imageio.stream.MemoryCacheImageInputStream;
import java.awt.image.BufferedImage;
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.file.*;
import java.nio.file.attribute.*;
import java.security.*;
import java.util.*;
import java.util.zip.CRC32;
import java.time.Duration;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import static java.nio.file.LinkOption.NOFOLLOW_LINKS;
import static java.nio.file.StandardOpenOption.*;
import static java.nio.file.attribute.PosixFilePermission.*;

/**
 * Isolated Linux filesystem object-byte adapter; never auto-registered as a Spring bean.
 * No business authorization or SQL verification is implied by a physical seal.
 * Use only with a separate current-authority/transaction boundary and a real approved scanner.
 */
public final class PrivateFilesystemStore {
    private static final int MAX_BYTES=10*1024*1024;
    private static final Set<PosixFilePermission> DIR=Set.of(OWNER_READ,OWNER_WRITE,OWNER_EXECUTE);
    private static final Set<PosixFilePermission> DRAFT=Set.of(OWNER_READ,OWNER_WRITE);
    private static final Set<PosixFilePermission> IMMUTABLE=Set.of(OWNER_READ);
    private static final byte[] PNG={(byte)137,80,78,71,13,10,26,10};

    public enum Reason { INVALID, NOT_FOUND_OR_UNAUTHORIZED, CONFLICT, UNAVAILABLE }
    public static final class Rejected extends RuntimeException {
        private final Reason reason;
        Rejected(Reason reason){super(reason.name());this.reason=reason;}
        public Reason reason(){return reason;}
    }
    static Rejected invalid(){return new Rejected(Reason.INVALID);}
    static Rejected missing(){return new Rejected(Reason.NOT_FOUND_OR_UNAUTHORIZED);}
    static Rejected conflict(){return new Rejected(Reason.CONFLICT);}
    static Rejected unavailable(){return new Rejected(Reason.UNAVAILABLE);}

    public record ObjectKey(String value) {
        public ObjectKey {if(value==null||!value.matches("[0-9a-f]{64}"))throw invalid();}
        public static ObjectKey allocate(SecureRandom random){
            byte[] bytes=new byte[32];Objects.requireNonNull(random).nextBytes(bytes);
            return new ObjectKey(HexFormat.of().formatHex(bytes));
        }
        @Override public String toString(){return "ObjectKey[redacted]";}
    }
    /** Physical immutable object evidence only. SQL policy decides VERIFIED. */
    public record Sealed(ObjectKey key, String sha256, String version, MediaIntentInput.Mime mime,
                         int byteCount,int width,int height) {
        public Sealed {
            if(key==null||sha256==null||!sha256.matches("[0-9a-f]{64}")
                    ||!Objects.equals(version,"v1-"+sha256)||mime==null
                    ||mime==MediaIntentInput.Mime.WEBP||byteCount<=0||byteCount>MAX_BYTES
                    ||width<=0||height<=0)throw invalid();
        }
        @Override public String toString(){return "Sealed[redacted]";}
    }
    public enum ScanVerdict { CLEAN, REJECTED, UNAVAILABLE }
    /** Must be injected. No permissive default. The caller owns scanner deployment/attestation. */
    @FunctionalInterface public interface ContentScanner {
        ScanVerdict scan(InputStream exactBytes, MediaIntentInput declaration) throws IOException;
    }
    private final Path root,quarantine,sealed;
    private final UserPrincipal owner;
    private final long maxPixels,quotaBytes,minFreeBytes;
    private final int maxEntries;
    private final ContentScanner scanner;
    // Do not queue or permit an unbounded number of decoded images when an
    // external scanner is slow. The real connector MUST also bound its transport.
    static final class ScanBudget{
        final Semaphore slots;final long nanos;
        ScanBudget(int parallel,Duration timeout){
            if(parallel<1||parallel>4||timeout==null||timeout.isZero()||timeout.isNegative()||timeout.compareTo(Duration.ofMinutes(1))>0)throw invalid();
            slots=new Semaphore(parallel);nanos=timeout.toNanos();
        }
    }
    private static final ScanBudget PROCESS_SCANS=new ScanBudget(2,Duration.ofSeconds(15));
    private final ScanBudget scans;
    public PrivateFilesystemStore(Path privateRoot,long pilotMaxPixels,long pilotQuotaBytes,int pilotMaxEntries,long minFreeBytes,ContentScanner scanner) {
        this(privateRoot,pilotMaxPixels,pilotQuotaBytes,pilotMaxEntries,minFreeBytes,scanner,PROCESS_SCANS);
    }
    PrivateFilesystemStore(Path privateRoot,long pilotMaxPixels,long pilotQuotaBytes,int pilotMaxEntries,long minFreeBytes,ContentScanner scanner,ScanBudget scans){
        this.scans=Objects.requireNonNull(scans);this.scanner=Objects.requireNonNull(scanner,"explicit scanner required");
        if(pilotMaxPixels<1||pilotMaxPixels>25_000_000||pilotQuotaBytes<1||pilotMaxEntries<1||pilotMaxEntries>100_000||minFreeBytes<1)throw invalid();
        this.maxPixels=pilotMaxPixels;this.quotaBytes=pilotQuotaBytes;this.maxEntries=pilotMaxEntries;this.minFreeBytes=minFreeBytes;
        try {
            root=Objects.requireNonNull(privateRoot).toAbsolutePath().normalize();
            // Require a separately provisioned, private directory. Refuse symlinked parents
            // and do not silently chmod an existing application or shared directory.
            if(!root.toRealPath().equals(root)||!Files.isDirectory(root,NOFOLLOW_LINKS))throw unavailable();
            owner=Files.getOwner(root,NOFOLLOW_LINKS);
            checkDir(root);
            quarantine=root.resolve("quarantine");
            sealed=root.resolve("sealed");
            initDir(quarantine);initDir(sealed);
            checkVolume();
        }catch(IOException|UnsupportedOperationException|SecurityException e){throw unavailable();}
    }
    private void initDir(Path path)throws IOException {
        try{Files.createDirectory(path,PosixFilePermissions.asFileAttribute(DIR));}
        catch(FileAlreadyExistsException ignored){}
        checkDir(path);
    }
    private void checkDir(Path p)throws IOException {
        if(!Files.isDirectory(p,NOFOLLOW_LINKS)||!p.toRealPath().equals(p)
                ||!owner.equals(Files.getOwner(p,NOFOLLOW_LINKS))||!DIR.equals(Files.getPosixFilePermissions(p,NOFOLLOW_LINKS)))
            throw unavailable();
    }
    private void checkVolume()throws IOException{
        FileStore volume=Files.getFileStore(root);
        if(!volume.equals(Files.getFileStore(quarantine))||!volume.equals(Files.getFileStore(sealed)))throw unavailable();
    }
    private void checkLayout()throws IOException{checkDir(root);checkDir(quarantine);checkDir(sealed);checkVolume();}
    /** The root must already be provisioned; no public or temporary fallback. */
    public void requireAvailable(){try{checkLayout();}catch(IOException|RuntimeException ex){throw unavailable();}}
    static void policy(MediaIntentInput input){
        if(input==null||input.mime()==MediaIntentInput.Mime.WEBP||input.size()>MAX_BYTES
                ||!Set.of(MediaIntentInput.Purpose.SERVICE_PHOTO,MediaIntentInput.Purpose.STORE_FRONT,
                           MediaIntentInput.Purpose.BUSINESS_LICENSE).contains(input.purpose()))
            throw invalid();
    }
    private static byte[] exact(InputStream input,int size)throws IOException {
        if(input==null||size<1||size>MAX_BYTES)throw invalid();
        byte[] b=input.readNBytes(size+1);
        if(b.length!=size)throw invalid();
        return b;
    }
    private void checkFile(Path path,Set<PosixFilePermission> permissions)throws IOException {
        BasicFileAttributes attrs=Files.readAttributes(path,BasicFileAttributes.class,NOFOLLOW_LINKS);
        if(!attrs.isRegularFile()||!owner.equals(Files.getOwner(path,NOFOLLOW_LINKS))
                ||!permissions.equals(Files.getPosixFilePermissions(path,NOFOLLOW_LINKS))
                ||!Objects.equals(1,Files.getAttribute(path,"unix:nlink",NOFOLLOW_LINKS)))
            throw unavailable();
    }
    private byte[] read(Path path,int expected,Set<PosixFilePermission> permissions)throws IOException {
        checkFile(path,permissions);
        try(var in=ChannelsInput.open(path)){
            return exact(in,expected);
        }
    }
    // Opaque names only; no path segments can be supplied by the client.
    private Path draft(ObjectKey key){return quarantine.resolve(key.value()+".blob");}
    private Path finalFile(ObjectKey key){return sealed.resolve(key.value()+".blob");}
    private static String sha(byte[] b) {
        try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(b));}
        catch(NoSuchAlgorithmException impossible){throw new IllegalStateException(impossible);}
    }
    private static void syncDirectory(Path dir)throws IOException {
        try(FileChannel channel=FileChannel.open(dir,READ)){channel.force(true);}
    }
    private void budget(int incoming)throws IOException {
        long used=0;int entries=0;
        for(Path dir:List.of(quarantine,sealed)){
            try(var children=Files.newDirectoryStream(dir)){
                for(Path p:children){
                    if(++entries>=maxEntries)throw unavailable();
                    BasicFileAttributes a=Files.readAttributes(p,BasicFileAttributes.class,NOFOLLOW_LINKS);
                    // Count unfinished/failed writes too; never silently clean historical objects.
                    if(!a.isRegularFile()||!owner.equals(Files.getOwner(p,NOFOLLOW_LINKS)))throw unavailable();
                    try{used=Math.addExact(used,a.size());}catch(ArithmeticException e){throw unavailable();}
                    if(used>quotaBytes-incoming)throw unavailable();
                }
            }
        }
        if(incoming>quotaBytes||used>quotaBytes-incoming
                ||Files.getFileStore(root).getUsableSpace()-incoming<minFreeBytes)throw unavailable();
    }
    private void existing(Path dst,byte[] content,Set<PosixFilePermission> permissions)throws IOException {
        try{if(!MessageDigest.isEqual(content,read(dst,content.length,permissions)))throw conflict();}
        catch(Rejected r){if(r.reason()==Reason.INVALID)throw conflict();throw r;}
    }
    private void writeOnce(Path dst,byte[] content,Set<PosixFilePermission> permissions)throws IOException {
        if(Files.exists(dst,NOFOLLOW_LINKS)){existing(dst,content,permissions);return;}
        budget(content.length);

        // Durable write first, atomically publish a hard link to a NEW name, never
        // use atomic rename's platform-dependent overwrite semantics.
        Path temp=Files.createTempFile(dst.getParent(),".part-",".tmp",PosixFilePermissions.asFileAttribute(DRAFT));
        boolean linked=false;
        try {
            try(FileChannel channel=FileChannel.open(temp,WRITE,NOFOLLOW_LINKS)){
                ByteBuffer b=ByteBuffer.wrap(content);
                while(b.hasRemaining())channel.write(b);
                channel.force(true);
            }
            Files.setPosixFilePermissions(temp,permissions);
            try(FileChannel channel=FileChannel.open(temp,READ,NOFOLLOW_LINKS)){channel.force(true);}
            try{Files.createLink(dst,temp);linked=true;}
            catch(FileAlreadyExistsException e){
                // Exact repeat is safe; different bytes (including a different size)
                // are a conflict. An unsafe file or disk error is never success.
                existing(dst,content,permissions);
            }
        } finally {
            Files.deleteIfExists(temp);
            syncDirectory(dst.getParent());
        }
        if(linked)checkFile(dst,permissions);
    }
    // Trusted buffered/test entry. Network integrations must use the bounded
    // gateway receive session. Never hold this store monitor across external reads.
    void putDraft(ObjectKey key, MediaIntentInput input, InputStream source){
        policy(input);Objects.requireNonNull(key);
        try {
            putDraftBytes(key,input,exact(source,input.size()));
        }catch(IOException|SecurityException|UnsupportedOperationException e){throw unavailable();}
    }
    // bytes is owned by the caller; no external callbacks during this critical section.
    synchronized void putDraftBytes(ObjectKey key, MediaIntentInput input, byte[] bytes){
        policy(input);Objects.requireNonNull(key);
        if(bytes==null||bytes.length!=input.size())throw invalid();
        try {
            checkLayout();
            if(Files.exists(finalFile(key),NOFOLLOW_LINKS))throw conflict();
            writeOnce(draft(key),bytes,DRAFT);
        }catch(IOException|SecurityException|UnsupportedOperationException e){throw unavailable();}
    }

    private record Dimensions(int width,int height){}
    private Dimensions decode(byte[] bytes,MediaIntentInput declared)throws IOException {
        boolean png=declared.mime()==MediaIntentInput.Mime.PNG;
        if(png)validatePng(bytes);
        else validateSingleJpeg(bytes);
        // Avoid ImageIO's global/disk cache and decode only after bounding pixels.
        try(var stream=new MemoryCacheImageInputStream(new ByteArrayInputStream(bytes))){
            Iterator<ImageReader> readers=ImageIO.getImageReaders(stream);
            if(!readers.hasNext())throw invalid();
            ImageReader reader=readers.next();
            try {
                if(!reader.getFormatName().equalsIgnoreCase(png?"PNG":"JPEG"))throw invalid();
                java.util.concurrent.atomic.AtomicBoolean warned=new java.util.concurrent.atomic.AtomicBoolean();
                reader.addIIOReadWarningListener((r,m)->warned.set(true));
                reader.setInput(stream,false,true);
                int width=reader.getWidth(0),height=reader.getHeight(0);
                if(width<=0||height<=0||(long)width*height>maxPixels)throw invalid();
                if(declared.purpose()==MediaIntentInput.Purpose.STORE_FRONT&&width!=height)throw invalid();
                if(reader.getNumImages(true)!=1)throw invalid();
                BufferedImage image=reader.read(0);
                if(image==null||warned.get()||image.getWidth()!=width||image.getHeight()!=height)throw invalid();
                image.flush();
                return new Dimensions(width,height);
            }finally{reader.dispose();}
        }
    }
    // Follow JPEG segment lengths and byte stuffing. Never mistake bytes inside a
    // comment/Exif thumbnail for EOI, nor progressive scans for multiple pictures.
    // The first actual EOI ends the only permitted image and must be exactly EOF.
    private static void validateSingleJpeg(byte[] b){
        if(b.length<4||(b[0]&255)!=0xff||(b[1]&255)!=0xd8)throw invalid();
        int pos=2;
        boolean inScan=false,sawScan=false;
        while(pos<b.length){
            if(inScan){
                while(pos<b.length&&(b[pos]&255)!=0xff)pos++;
                if(pos==b.length)throw invalid();
            }else if((b[pos]&255)!=0xff)throw invalid();
            while(pos<b.length&&(b[pos]&255)==0xff)pos++;
            if(pos==b.length)throw invalid();
            int marker=b[pos++]&255;
            if(marker==0||marker>=0xd0&&marker<=0xd7){
                if(!inScan)throw invalid();
                continue;
            }
            if(marker==0xd8)throw invalid();
            if(marker==0xd9){
                if(!sawScan||pos!=b.length)throw invalid();
                return;
            }
            if(marker==0x01)continue; // standalone TEM
            if(b.length-pos<2)throw invalid();
            int length=((b[pos]&255)<<8)|(b[pos+1]&255);
            if(length<2||length>b.length-pos)throw invalid();
            pos+=length;
            inScan=marker==0xda||(inScan&&marker==0xdc); // SOS or in-scan DNL
            if(marker==0xda)sawScan=true;
        }
        throw invalid(); // no EOI
    }
    // PNG must have exact chunk lengths and CRC and no appended bytes after IEND.
    private static void validatePng(byte[] bytes) {
        if(bytes.length<PNG.length+12||!Arrays.equals(PNG,Arrays.copyOf(bytes,PNG.length)))throw invalid();
        int at=PNG.length,width=0,height=0;
        boolean first=true,seenEnd=false,animationControl=false,singleDefaultFrame=false,seenData=false;
        while(at<bytes.length){
            if(bytes.length-at<12)throw invalid();
            long length=Integer.toUnsignedLong(ByteBuffer.wrap(bytes,at,4).getInt());
            if(length>bytes.length-at-12L)throw invalid();
            int len=(int)length,kind=ByteBuffer.wrap(bytes,at+4,4).getInt();
            if(first){
                if(kind!=0x49484452||len!=13)throw invalid();
                width=ByteBuffer.wrap(bytes,at+8,4).getInt();height=ByteBuffer.wrap(bytes,at+12,4).getInt();
                first=false;
            }
            CRC32 crc=new CRC32();crc.update(bytes,at+4,len+4);
            if(crc.getValue()!=Integer.toUnsignedLong(ByteBuffer.wrap(bytes,at+8+len,4).getInt()))throw invalid();
            // Standard PNG readers may expose only the default image of an APNG.
            // A one-frame wrapper is unambiguous only if its single frame is IDAT
            // itself (full canvas, origin 0,0). No second/default-only frame.
            if(kind==0x6163544c){ // acTL
                if(animationControl||seenData||len!=8||ByteBuffer.wrap(bytes,at+8,4).getInt()!=1)throw invalid();
                animationControl=true;
            }else if(kind==0x6663544c){ // fcTL
                if(!animationControl||singleDefaultFrame||seenData||len!=26)throw invalid();
                ByteBuffer frame=ByteBuffer.wrap(bytes,at+8,len);
                if(frame.getInt()!=0||frame.getInt()!=width||frame.getInt()!=height||frame.getInt()!=0||frame.getInt()!=0
                        ||(bytes[at+8+24]&255)>2||(bytes[at+8+25]&255)>1)throw invalid();
                singleDefaultFrame=true;
            }else if(kind==0x66644154){ // fdAT contains animation data other than IDAT
                throw invalid();
            }else if(kind==0x49444154){ // IDAT
                if(animationControl&&!singleDefaultFrame)throw invalid();
                seenData=true;
            }
            at+=12+len;
            if(kind==0x49454e44){if(len!=0||at!=bytes.length)throw invalid();seenEnd=true;break;}
        }
        if(!seenEnd||!seenData)throw invalid();
    }

    private record Checked(byte[] bytes,Dimensions dim,String digest){}
    private Checked checkForSeal(ObjectKey key,MediaIntentInput input){
        try{
            byte[] bytes;
            synchronized(this){checkLayout();bytes=read(draft(key),input.size(),DRAFT);}
            Dimensions dim;
            try{dim=decode(bytes,input);}
            catch(Rejected e){throw e;}catch(IOException|RuntimeException e){throw invalid();}
            ScanVerdict verdict;
            try{verdict=scanner.scan(new ByteArrayInputStream(bytes),input);}
            catch(IOException|RuntimeException e){throw unavailable();}
            if(verdict==ScanVerdict.REJECTED)throw invalid();
            if(verdict!=ScanVerdict.CLEAN)throw unavailable();
            return new Checked(bytes,dim,sha(bytes));
        }catch(NoSuchFileException e){throw missing();}
        catch(IOException|SecurityException|UnsupportedOperationException e){throw unavailable();}
    }
    public Sealed seal(ObjectKey key,MediaIntentInput input){
        policy(input);Objects.requireNonNull(key);
        if(!scans.slots.tryAcquire())throw unavailable();
        // A timed-out scanner that has not honored cancellation keeps its slot
        // until it really exits; importantly, a late result can never publish.
        AtomicInteger parties=new AtomicInteger(2);
        Runnable release=()->{if(parties.decrementAndGet()==0)scans.slots.release();};
        FutureTask<Checked> future=new FutureTask<>(()->checkForSeal(key,input));
        long due=System.nanoTime()+scans.nanos;
        Thread worker;
        try{worker=Thread.startVirtualThread(()->{try{future.run();}finally{release.run();}});}
        catch(RuntimeException|Error ex){scans.slots.release();throw ex;}
        try {
            Checked checked=future.get(Math.max(0,due-System.nanoTime()),TimeUnit.NANOSECONDS);
            synchronized(this){
                checkLayout();
                if(!MessageDigest.isEqual(checked.bytes(),read(draft(key),input.size(),DRAFT)))throw conflict();
                if(System.nanoTime()-due>=0)throw unavailable();
                writeOnce(finalFile(key),checked.bytes(),IMMUTABLE);
                return new Sealed(key,checked.digest(),"v1-"+checked.digest(),input.mime(),input.size(),checked.dim().width(),checked.dim().height());
            }
        }catch(InterruptedException e){
            worker.interrupt();Thread.currentThread().interrupt();throw unavailable();
        }catch(TimeoutException e){worker.interrupt();throw unavailable();}
        catch(ExecutionException e){if(e.getCause() instanceof Rejected r)throw r;throw unavailable();}
        catch(NoSuchFileException e){throw missing();}
        catch(IOException|SecurityException|UnsupportedOperationException e){throw unavailable();}
        finally{release.run();}
    }
    /** Caller must already hold authority for the exact immutable SQL version. */
    public synchronized byte[] readSealed(Sealed expected){
        Objects.requireNonNull(expected);
        try {
            checkLayout();
            byte[] b;
            try{b=read(finalFile(expected.key()),expected.byteCount(),IMMUTABLE);}
            catch(Rejected r){
                // Unlike a submitted upload, an unexpected length in durable storage
                // is a server-side integrity failure. Never send partial content.
                if(r.reason()==Reason.INVALID)throw unavailable();
                throw r;
            }
            if(!MessageDigest.isEqual(sha(b).getBytes(java.nio.charset.StandardCharsets.US_ASCII),
                    expected.sha256().getBytes(java.nio.charset.StandardCharsets.US_ASCII)))throw unavailable();
            return b;
        }catch(NoSuchFileException e){throw missing();}
        catch(IOException|SecurityException|UnsupportedOperationException e){throw unavailable();}
    }
    private static final class ChannelsInput {
        static InputStream open(Path path)throws IOException {
            return java.nio.channels.Channels.newInputStream(FileChannel.open(path,READ,NOFOLLOW_LINKS));
        }
    }
}
