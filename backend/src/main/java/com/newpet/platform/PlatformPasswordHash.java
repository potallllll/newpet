package com.newpet.platform;

import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;

/** Independent platform web passwords. No default password, no stored plaintext. */
public final class PlatformPasswordHash {
    private static final String ID = "pbkdf2-sha256-v1";
    private static final int ITERATIONS = 600_000;
    private static final int SALT_BYTES = 16;
    private static final int HASH_BYTES = 32;
    private final SecureRandom random = new SecureRandom();

    public String hash(char[] password) {
        if (password == null || password.length < 12 || password.length > 128)
            throw new IllegalArgumentException("Password length must be between 12 and 128 characters");
        byte[] salt = new byte[SALT_BYTES];
        random.nextBytes(salt);
        byte[] digest = derive(password, salt);
        try {
            return ID + "$" + ITERATIONS + "$" + Base64.getEncoder().encodeToString(salt)
                    + "$" + Base64.getEncoder().encodeToString(digest);
        } finally {
            Arrays.fill(digest, (byte)0);
        }
    }

    public boolean verify(char[] password, String encoded) {
        if (password == null || password.length < 1 || password.length > 128 || encoded == null) return false;
        String[] parts = encoded.split("\\$", -1);
        if (parts.length != 4 || !ID.equals(parts[0]) || !Integer.toString(ITERATIONS).equals(parts[1])) return false;
        try {
            byte[] salt = Base64.getDecoder().decode(parts[2]);
            byte[] expected = Base64.getDecoder().decode(parts[3]);
            if (salt.length != SALT_BYTES || expected.length != HASH_BYTES) return false;
            byte[] actual = derive(password, salt);
            try { return MessageDigest.isEqual(expected, actual); }
            finally { Arrays.fill(actual, (byte)0); Arrays.fill(expected, (byte)0); }
        } catch (IllegalArgumentException invalid) { return false; }
    }

    private static byte[] derive(char[] password, byte[] salt) {
        PBEKeySpec spec = new PBEKeySpec(password, salt, ITERATIONS, HASH_BYTES * 8);
        try {
            return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).getEncoded();
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("Platform password hashing unavailable", e);
        } finally { spec.clearPassword(); }
    }
}
