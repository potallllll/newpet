package com.newpet.coupon;

import static org.junit.jupiter.api.Assertions.*;
import com.newpet.core.Fault;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;

class LocalInviteVaultTest {
    private static String open(LocalInviteVault vault,InviteTokens.Seal s,String aad){
        return vault.open(s.keyRef(),s.wrapped(),s.nonce(),s.ciphertext(),aad);
    }
    private static void unavailable(org.junit.jupiter.api.function.Executable f){
        Fault x=assertThrows(Fault.class,f);
        assertEquals(503,x.status);
        assertEquals("DEPENDENCY_UNAVAILABLE",x.code);
        assertNull(x.detail);
    }
    private static byte[] flip(byte[] b){byte[] x=b.clone();x[x.length-1]^=1;return x;}

    @Test void rotationRetainsTheOldEnvelopeAndSeparateLookup(){
        var vault=new LocalInviteVault();
        var code=vault.code();
        var hash=vault.digest("1",code);
        var old=vault.seal(code,"receipt-1");
        vault.fixtureKeys().rotate();
        var current=vault.seal(code,"receipt-2");
        assertFalse(Arrays.equals(old.keyRef(),current.keyRef()));
        assertEquals(code,open(vault,old,"receipt-1"));
        assertEquals(code,open(vault,current,"receipt-2"));
        assertArrayEquals(hash,vault.digest("1",code));
        assertFalse(Arrays.equals(hash,vault.digest("2",code)));
    }
    @Test void unknownVersionAndAnyMalformedOrTamperedComponentsFailClosed(){
        var vault=new LocalInviteVault();var s=vault.seal(vault.code(),"store/audit/deadline");
        String a="store/audit/deadline";
        unavailable(()->vault.open(new byte[0],s.wrapped(),s.nonce(),s.ciphertext(),a));
        unavailable(()->vault.open("unknown".getBytes(StandardCharsets.US_ASCII),s.wrapped(),s.nonce(),s.ciphertext(),a));
        unavailable(()->vault.open(s.keyRef(),flip(s.wrapped()),s.nonce(),s.ciphertext(),a));
        unavailable(()->vault.open(s.keyRef(),s.wrapped(),flip(s.nonce()),s.ciphertext(),a));
        unavailable(()->vault.open(s.keyRef(),s.wrapped(),s.nonce(),flip(s.ciphertext()),a));
        unavailable(()->open(vault,s,a+"/changed"));
        unavailable(()->vault.open(s.keyRef(),null,s.nonce(),s.ciphertext(),a));
    }
    @Test void missingOldVersionCannotFallBackToTheActiveVersion(){
        var vault=new LocalInviteVault();var code=vault.code();
        var old=vault.seal(code,"r1");vault.fixtureKeys().rotate();
        var live=vault.seal(code,"r2");vault.fixtureKeys().retire(1);
        unavailable(()->open(vault,old,"r1"));
        assertEquals(code,open(vault,live,"r2"));
        assertThrows(IllegalArgumentException.class,()->vault.fixtureKeys().retire(2));
    }
    @Test void temporaryLossDoesNotCreateAFallbackKey(){
        var vault=new LocalInviteVault();var code=vault.code();
        var s=vault.seal(code,"r1");vault.fixtureKeys().available(false);
        unavailable(()->open(vault,s,"r1"));
        unavailable(()->vault.seal(code,"r2"));
        vault.fixtureKeys().available(true);
        assertEquals(code,open(vault,s,"r1"));
        assertArrayEquals(s.keyRef(),vault.seal(code,"r2").keyRef());
    }
    @Test void aSeparateProcessWouldNotShareEphemeralMaterial(){
        var issuer=new LocalInviteVault();var another=new LocalInviteVault();var code=issuer.code();
        var first=issuer.seal(code,"r1");var second=another.seal(code,"r1");
        assertArrayEquals(first.keyRef(),second.keyRef());
        assertFalse(Arrays.equals(issuer.digest("1",code),another.digest("1",code)));
        unavailable(()->open(another,first,"r1"));
    }
    @Test void issuedTermsAuthenticationIsIndependentOfWrappingRotationAndOfTheLookupDomain(){
        var vault=new LocalInviteVault();var same="canonical-original-audit";
        var initial=vault.signIssuedTerms(same);
        vault.fixtureKeys().rotate();
        var after=vault.signIssuedTerms(same);
        assertEquals(initial.keyRef(),after.keyRef());
        assertArrayEquals(initial.tag(),after.tag());
        assertFalse(Arrays.equals(initial.tag(),vault.digest("1",same)));
        assertFalse(new LocalInviteVault().verifyIssuedTerms(initial.keyRef(),same,initial.tag()));
    }
    @Test void signingRotationUsesTheNewRefButContinuesVerifyingTheOldExactRef(){
        var vault=new LocalInviteVault();var same="canonical-original-audit";
        var old=vault.signIssuedTerms(same);
        var lookup=vault.digest("5","fixture-short-lived-code");
        var wrap=vault.seal(vault.code(),"bindings").keyRef();
        vault.fixtureProofKeys().rotate();
        var active=vault.signIssuedTerms(same);
        assertNotEquals(old.keyRef(),active.keyRef());
        assertTrue(vault.verifyIssuedTerms(old.keyRef(),same,old.tag()));
        assertTrue(vault.verifyIssuedTerms(active.keyRef(),same,active.tag()));
        assertFalse(vault.verifyIssuedTerms(active.keyRef(),same,old.tag()));
        assertFalse(vault.verifyIssuedTerms(old.keyRef(),same+"/changed",old.tag()));
        assertArrayEquals(lookup,vault.digest("5","fixture-short-lived-code"));
        assertArrayEquals(wrap,vault.seal(vault.code(),"bindings-2").keyRef());
        assertThrows(IllegalArgumentException.class,()->vault.fixtureProofKeys().retire(2));
        vault.fixtureProofKeys().retire(1);
        assertFalse(vault.verifyIssuedTerms(old.keyRef(),same,old.tag()));
        assertTrue(vault.verifyIssuedTerms(active.keyRef(),same,active.tag()));
    }
    @Test void absentUnknownUnversionedProofsAreNotInferredFromCurrentKey(){
        var vault=new LocalInviteVault();var s=vault.signIssuedTerms("audit");
        assertFalse(vault.verifyIssuedTerms(null,"audit",s.tag()));
        assertFalse(vault.verifyIssuedTerms(s.keyRef()+"55","audit",s.tag()));
        assertFalse(vault.verifyIssuedTerms(" "+s.keyRef(),"audit",s.tag()));
        assertFalse(vault.verifyIssuedTerms(s.keyRef(),"audit",null));
        assertFalse(vault.verifyIssuedTerms(s.keyRef(),"audit",new byte[31]));
        assertFalse(vault.verifyIssuedTerms(s.keyRef(),"audit",flip(s.tag())));
        var copied=s.tag();copied[0]^=1;
        assertFalse(vault.verifyIssuedTerms(s.keyRef(),"audit",copied));
        assertTrue(vault.verifyIssuedTerms(s.keyRef(),"audit",s.tag()));
    }
    @Test void proofOutageCannotIssueOrOpenButDoesNotModifyIndependentWrappingOrLookup(){
        var vault=new LocalInviteVault();var s=vault.signIssuedTerms("audit");
        var code=vault.code();var cipher=vault.seal(code,"envelope");
        var hash=vault.digest("9",code);
        vault.fixtureProofKeys().available(false);
        unavailable(()->vault.signIssuedTerms("new"));
        unavailable(()->vault.verifyIssuedTerms(s.keyRef(),"audit",s.tag()));
        assertEquals(code,open(vault,cipher,"envelope"));
        assertArrayEquals(hash,vault.digest("9",code));
        vault.fixtureProofKeys().available(true);
        assertTrue(vault.verifyIssuedTerms(s.keyRef(),"audit",s.tag()));
        assertEquals(s.keyRef(),vault.signIssuedTerms("new").keyRef());
    }
    @Test void issuedProofReturnsPairedVersionEvenDuringConcurrentRotation()throws Exception{
        var vault=new LocalInviteVault();var start=new CountDownLatch(1);
        try(var pool=Executors.newFixedThreadPool(2)){
            var reader=pool.submit(()->{
                if(!start.await(5,TimeUnit.SECONDS))throw new IllegalStateException("Fixture start timed out");
                for(int i=0;i<50;i++){
                    var binding="proof-binding-"+i;
                    var signed=vault.signIssuedTerms(binding);
                    assertTrue(vault.verifyIssuedTerms(signed.keyRef(),binding,signed.tag()));
                }
                return null;
            });
            var rotator=pool.submit(()->{start.countDown();for(int i=0;i<50;i++)vault.fixtureProofKeys().rotate();});
            reader.get(10,TimeUnit.SECONDS);rotator.get(10,TimeUnit.SECONDS);
        }
    }
    @Test void issuerPersistableSealKeepsTheRightPairedVersionDuringRotation()throws Exception{
        var vault=new LocalInviteVault();var start=new CountDownLatch(1);
        try(var pool=Executors.newFixedThreadPool(2)){
            var reader=pool.submit(()->{
                if(!start.await(5,TimeUnit.SECONDS))throw new IllegalStateException("Fixture start timed out");
                for(int i=0;i<50;i++){
                    var code=vault.code();var aad="binding-"+i;
                    assertEquals(code,open(vault,vault.seal(code,aad),aad));
                }
                return null;
            });
            var rotator=pool.submit(()->{ start.countDown(); for(int i=0;i<50;i++)vault.fixtureKeys().rotate(); });
            reader.get(10,TimeUnit.SECONDS);rotator.get(10,TimeUnit.SECONDS);
        }
    }
}
