package com.newpet.core;

public final class Fault extends RuntimeException {
    public final int status;
    public final String code;
    public final String detail;

    public Fault(int status, String code) {
        this(status, code, null);
    }

    public Fault(int status, String code, String detail) {
        super(code);
        this.status = status;
        this.code = code;
        this.detail = detail;
    }

    public static Fault bad() {
        return new Fault(400, "INVALID_REQUEST");
    }

    public static Fault missing() {
        return new Fault(404, "NOT_FOUND");
    }

    public static Fault unavailable() {
        return new Fault(503, "DEPENDENCY_UNAVAILABLE");
    }

    public static Fault invalidProof() {
        return new Fault(401, "INVALID_AUTH_PROOF");
    }
}
