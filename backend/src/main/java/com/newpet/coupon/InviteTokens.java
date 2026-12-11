package com.newpet.coupon;

/** Replaceable sealing/lookup boundary. The executable JAR deliberately has no key provider. Test adapters cannot ship as defaults. */
interface InviteTokens {
    record Seal(byte[] keyRef,byte[] wrapped,byte[] nonce,byte[] ciphertext) {}
    /** One atomic signer result, never reconstruct a key label using a second provider call. */
    record IssuedTermsProof(String keyRef,byte[] tag) {
        public IssuedTermsProof {
            if(keyRef==null||keyRef.isBlank()||tag==null||tag.length!=32)
                throw new IllegalArgumentException("Invalid issued-terms proof");
            tag=tag.clone();
        }
        @Override public byte[] tag(){return tag.clone();}
    }
    String code();
    byte[] digest(String store,String code);
    IssuedTermsProof signIssuedTerms(String binding);
    boolean verifyIssuedTerms(String keyRef,String binding,byte[] tag);
    Seal seal(String code,String aad);
    String open(byte[] label,byte[] wrapped,byte[] nonce,byte[] ciphertext,String aad);
}
