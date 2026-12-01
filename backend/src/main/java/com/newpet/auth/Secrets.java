package com.newpet.auth;

import com.newpet.core.Fault;

import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

import javax.crypto.*;
import javax.crypto.spec.*;

@Component
public class Secrets {
    private final SecureRandom random = new SecureRandom();
    private final byte[] key;
    final byte[] epoch;

    Secrets(Environment env) {
        boolean local = env.getProperty("newpet.auth.mock-auth-enabled", Boolean.class, false);
        key = configured(env.getProperty("NEWPET_AUTH_KEY"), 32, local);
        epoch = configured(env.getProperty("NEWPET_SESSION_EPOCH"), 16, local);
    }

    private byte[] configured(String value, int length, boolean local) {
        if (value == null || value.isBlank()) return local ? random(length) : null;
        byte[] decoded = Base64.getDecoder().decode(value);
        if (decoded.length != length) throw new IllegalArgumentException("Invalid K2 key length");
        return decoded;
    }

    void ready() {
        if (key == null || epoch == null) throw Fault.unavailable();
    }

    byte[] random(int n) {
        byte[] bytes = new byte[n];
        random.nextBytes(bytes);
        return bytes;
    }

    static String b64(byte[] bytes) {
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    String token() {
        ready();
        return b64(random(32));
    }

    public static byte[] digest(String value) {
        try {
            return MessageDigest.getInstance("SHA-256")
                    .digest(value.getBytes(StandardCharsets.UTF_8));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException(e);
        }
    }

    public String tag(String domain, String value) {
        ready();
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(key, "HmacSHA256"));
            return b64(mac.doFinal((domain + "\0" + value).getBytes(StandardCharsets.UTF_8)));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException(e);
        }
    }

    byte[] crypt(boolean encrypt, byte[] input, String associated) {
        return crypt("challenge-key", encrypt, input, associated);
    }

    byte[] crypt(String domain, boolean encrypt, byte[] input, String associated) {
        return aes(Base64.getUrlDecoder().decode(tag(domain, "v1")), encrypt, input, associated);
    }

    byte[] aes(byte[] key, boolean encrypt, byte[] input, String associated) {
        ready();
        try {
            byte[] iv = encrypt ? random(12) : Arrays.copyOf(input, 12);
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(
                    encrypt ? Cipher.ENCRYPT_MODE : Cipher.DECRYPT_MODE,
                    new SecretKeySpec(key, "AES"),
                    new GCMParameterSpec(128, iv));
            cipher.updateAAD(associated.getBytes(StandardCharsets.UTF_8));
            if (!encrypt) return cipher.doFinal(input, 12, input.length - 12);
            byte[] ciphertext = cipher.doFinal(input);
            return ByteBuffer.allocate(12 + ciphertext.length).put(iv).put(ciphertext).array();
        } catch (GeneralSecurityException e) {
            throw Fault.invalidProof();
        }
    }
}
