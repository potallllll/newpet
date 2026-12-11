package com.newpet.coupon;

import com.newpet.core.Fault;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;
import java.util.HashMap;
import java.util.Map;
import javax.crypto.Cipher;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import org.springframework.context.annotation.Conditional;
import org.springframework.stereotype.Component;

/** Isolated fixture only. All key material is synthetic and lives in this process, not an actual KMS. */
@Component
@Conditional(InviteCandidateGate.class)
final class LocalInviteVault implements InviteTokens {
    private static final int CODE_LENGTH=43, TAG_LENGTH=16, WRAPPED_LENGTH=60;
    private final SecureRandom random=new SecureRandom();
    private final byte[] lookup=bytes(32);
    private final FixtureKeys keys=new FixtureKeys(random);
    private final FixtureProofKeys proofs=new FixtureProofKeys(random);
    FixtureKeys fixtureKeys(){return keys;}
    FixtureProofKeys fixtureProofKeys(){return proofs;}

    private byte[] bytes(int length){byte[] b=new byte[length];random.nextBytes(b);return b;}
    @Override public String code(){return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes(32));}
    @Override public byte[] digest(String store,String code){
        return hmac(lookup,"ordinary-invite-v05\0"+store+"\0"+code);
    }
    @Override public IssuedTermsProof signIssuedTerms(String binding){
        return proofs.sign(binding);
    }
    @Override public boolean verifyIssuedTerms(String keyRef,String binding,byte[] tag){
        return proofs.verify(keyRef,binding,tag);
    }
    private static byte[] hmac(byte[] material,String claim){
        try{
            var mac=Mac.getInstance("HmacSHA256");mac.init(new SecretKeySpec(material,"HmacSHA256"));
            return mac.doFinal(claim.getBytes(StandardCharsets.UTF_8));
        }catch(GeneralSecurityException e){throw Fault.unavailable();}
    }
    private static byte[] crypt(int mode,byte[] key,byte[] iv,byte[] src,String aad)throws GeneralSecurityException{
        var c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(mode,new SecretKeySpec(key,"AES"),new GCMParameterSpec(128,iv));
        c.updateAAD(aad.getBytes(StandardCharsets.UTF_8));
        return c.doFinal(src);
    }
    @Override public Seal seal(String code,String aad){
        byte[] dek=bytes(32),iv=bytes(12);
        try{
            var w=keys.wrap(dek,aad);
            return new Seal(w.keyRef(),w.blob(),iv,
                    crypt(Cipher.ENCRYPT_MODE,dek,iv,code.getBytes(StandardCharsets.US_ASCII),aad+"/code"));
        }catch(GeneralSecurityException e){throw Fault.unavailable();}
        finally{Arrays.fill(dek,(byte)0);}
    }
    @Override public String open(byte[] label,byte[] wrapped,byte[] iv,byte[] ciphertext,String aad){
        if(label==null||label.length==0||label.length>192||wrapped==null||wrapped.length!=WRAPPED_LENGTH
                ||iv==null||iv.length!=12||ciphertext==null||ciphertext.length!=CODE_LENGTH+TAG_LENGTH)
            throw Fault.unavailable();
        byte[] dek=null, plain=null;
        try{
            dek=keys.unwrap(label,wrapped,aad);
            if(dek.length!=32)throw Fault.unavailable();
            plain=crypt(Cipher.DECRYPT_MODE,dek,iv,ciphertext,aad+"/code");
            String code=new String(plain,StandardCharsets.US_ASCII);
            if(!code.matches("[A-Za-z0-9_-]{43}"))throw Fault.unavailable();
            return code;
        }catch(GeneralSecurityException e){throw Fault.unavailable();}
        finally{
            if(dek!=null)Arrays.fill(dek,(byte)0);
            if(plain!=null)Arrays.fill(plain,(byte)0);
        }
    }

    /** Separate synthetic signing/verification material. Rotation never changes the lookup or wrap domains. */
    static final class FixtureProofKeys {
        private static final java.util.regex.Pattern REF=java.util.regex.Pattern.compile(
                "local-invite-proof-v10:[A-Za-z0-9_-]{16}:[1-9][0-9]{0,9}");
        private final SecureRandom random;
        private final String prefix;
        private final Map<String,byte[]> ring=new HashMap<>();
        private int active;
        private boolean available=true;
        FixtureProofKeys(SecureRandom random){
            this.random=random;
            var perProcess=new byte[12];random.nextBytes(perProcess);
            prefix="local-invite-proof-v10:"+Base64.getUrlEncoder().withoutPadding().encodeToString(perProcess)+":";
            rotate();
        }
        synchronized void rotate(){
            int next=Math.incrementExact(active);
            byte[] key=new byte[32];random.nextBytes(key);
            ring.put(prefix+next,key);active=next;
        }
        synchronized void retire(int version){
            if(version<1||version>=active)throw new IllegalArgumentException("Only inactive synthetic proof versions can be retired");
            byte[] old=ring.remove(prefix+version);
            if(old!=null)Arrays.fill(old,(byte)0);
        }
        synchronized void available(boolean value){available=value;}
        private void ready(){if(!available)throw Fault.unavailable();}
        private static byte[] tag(byte[] key,String label,String binding){
            return hmac(key,"newpet-ordinary-issued-proof-v1\0"+label+"\0"+binding);
        }
        // Return the actual signer and MAC together. Later rotation cannot mislabel this proof.
        synchronized IssuedTermsProof sign(String binding){
            ready();
            String label=prefix+active;
            return new IssuedTermsProof(label,tag(ring.get(label),label,binding));
        }
        synchronized boolean verify(String label,String binding,byte[] expected){
            if(label==null||!REF.matcher(label).matches()||expected==null||expected.length!=32)return false;
            byte[] key=ring.get(label);
            if(key==null)return false; // Never try alternate versions or the currently active signer.
            ready();
            byte[] actual=tag(key,label,binding);
            try{return java.security.MessageDigest.isEqual(expected,actual);}
            finally{Arrays.fill(actual,(byte)0);}
        }
    }

    /** Only invoked by the in-process test harness; no configuration or endpoint mutates keys. */
    static final class FixtureKeys {
        private record Wrapped(byte[] keyRef,byte[] blob) {}
        private final SecureRandom random;
        private final Map<String,byte[]> ring=new HashMap<>();
        private int active;
        private boolean available=true;
        FixtureKeys(SecureRandom random){this.random=random;rotate();}
        private static String ref(int n){return "local-invite-memory-v07:"+n;}
        synchronized void rotate(){
            int next=Math.incrementExact(active);
            byte[] key=new byte[32];random.nextBytes(key);
            ring.put(ref(next),key);active=next;
        }
        synchronized void retire(int version){
            if(version<1||version>=active)throw new IllegalArgumentException("Only inactive synthetic versions can be retired");
            byte[] old=ring.remove(ref(version));
            if(old!=null)Arrays.fill(old,(byte)0);
        }
        synchronized void available(boolean value){available=value;}
        private byte[] key(String label){
            if(!available)throw Fault.unavailable();
            byte[] key=ring.get(label);
            if(key==null)throw Fault.unavailable();
            return key;
        }
        // Pair the selected version and returned wrapped bytes while holding the same lock.
        synchronized Wrapped wrap(byte[] dek,String aad)throws GeneralSecurityException{
            String label=ref(active);
            byte[] iv=new byte[12];random.nextBytes(iv);
            byte[] enc=crypt(Cipher.ENCRYPT_MODE,key(label),iv,dek,aad+"/wrap/"+label);
            byte[] blob=Arrays.copyOf(iv,WRAPPED_LENGTH);
            System.arraycopy(enc,0,blob,iv.length,enc.length);
            return new Wrapped(label.getBytes(StandardCharsets.US_ASCII),blob);
        }
        synchronized byte[] unwrap(byte[] label,byte[] wrapped,String aad)throws GeneralSecurityException{
            String version=new String(label,StandardCharsets.US_ASCII);
            return crypt(Cipher.DECRYPT_MODE,key(version),Arrays.copyOf(wrapped,12),
                    Arrays.copyOfRange(wrapped,12,wrapped.length),aad+"/wrap/"+version);
        }
    }
}
