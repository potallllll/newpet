package com.newpet.media.localpilot;

import java.nio.ByteBuffer;
import java.time.Duration;
import java.util.Objects;
import java.util.concurrent.*;
import java.util.function.Consumer;

import static com.newpet.media.localpilot.PrivateFilesystemStore.*;

/** Bounded application-level body reception. Transport feeds available chunks;
 * the gateway does not run a blocking socket/source read while holding any lock.
 * Call finish only at confirmed request EOF. abortTransport (trusted adapter)
 * MUST promptly abort this one request and must not drain the rest of the body.
 * Never allocate a full body in the HTTP adapter or queue unbounded chunks. */
public final class UploadIngress {
    private UploadIngress(){}
    private static final ScheduledThreadPoolExecutor TIMER=new ScheduledThreadPoolExecutor(1,
            Thread.ofPlatform().daemon().name("media-body-deadlines").factory());
    static {TIMER.setRemoveOnCancelPolicy(true);}
    // Process-wide, shared across every normal gateway instance in this JVM.
    static final Budget PROCESS=new Budget(32L<<20,16,Duration.ofSeconds(15));
    static final class Budget {
        private final long limit; private final int requests; private final long duration;
        private long held; private int active;
        Budget(long bytes,int requests,Duration deadline){
            if(bytes<1||requests<1||deadline==null||deadline.isNegative()||deadline.isZero()
                    ||deadline.compareTo(Duration.ofMinutes(1))>0)throw invalid();
            limit=bytes;this.requests=requests;duration=deadline.toNanos();
        }
        synchronized long bytesInUse(){return held;}
        synchronized int active(){return active;}
        private synchronized void acquire(int size){
            if(size<=0||size>limit-held||active>=requests)throw unavailable();
            active++;held+=size;
        }
        private synchronized void release(int size){active--;held-=size;}
        Body begin(int size,Runnable abortTransport,Consumer<byte[]> commit){
            Objects.requireNonNull(abortTransport);Objects.requireNonNull(commit);acquire(size);
            try{return new Body(this,size,abortTransport,commit);}
            catch(RuntimeException|Error ex){release(size);throw ex;}
        }
    }

    public static final class Body implements AutoCloseable {
        private final Budget budget; private final int size; private final long due;
        private final Runnable abortTransport; private final Consumer<byte[]> commit;
        private final ScheduledFuture<?> timer;
        private byte[] buffer; private int received;
        private Body(Budget budget,int size,Runnable abortTransport,Consumer<byte[]> commit){
            this.budget=budget;this.size=size;this.abortTransport=abortTransport;this.commit=commit;
            this.due=System.nanoTime()+budget.duration;buffer=new byte[size];
            timer=TIMER.schedule(this::expire,budget.duration,TimeUnit.NANOSECONDS);
        }
        private synchronized void expire(){
            if(buffer==null)return;
            buffer=null;budget.release(size);
            // No transport or other external callback may block the one shared timer.
            Thread.startVirtualThread(abortTransport);
        }
        private void open(){
            if(buffer==null)throw unavailable();
            if(System.nanoTime()-due>=0){expire();throw unavailable();}
        }
        public synchronized void accept(ByteBuffer chunk){
            open();
            if(chunk==null||chunk.remaining()>size-received){close();throw invalid();}
            int n=chunk.remaining();chunk.get(buffer,received,n);received+=n;
        }
        public void finish(){
            final byte[] complete;
            synchronized(this){
                open();
                if(received!=size){close();throw invalid();}
                complete=buffer;buffer=null;timer.cancel(false);
            }
            // Reservation stays charged while the complete byte buffer is in use.
            try{commit.accept(complete);}finally{budget.release(size);}
        }
        @Override public synchronized void close(){
            if(buffer!=null){buffer=null;timer.cancel(false);budget.release(size);}
        }
        @Override public String toString(){return "UploadBody[redacted]";}
    }
}
