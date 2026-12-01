package com.newpet.core;

import static com.newpet.core.Data.*;

import com.newpet.auth.Secrets;

import org.springframework.stereotype.Component;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;

@Component
public class Pages {
    private final Secrets secrets;

    Pages(Secrets secrets) {
        this.secrets = secrets;
    }

    public int size(Integer limit) {
        if (limit == null) return 20;
        if (limit < 1 || limit > 50) throw Fault.bad();
        return limit;
    }

    public String after(String cursor, String scope) {
        return cursor == null ? "0" : id(verifiedPosition(cursor, scope));
    }

    public String verifiedPosition(String cursor, String scope) {
        if (cursor.length() > 2048) throw Fault.bad();
        int separator = cursor.lastIndexOf('.');
        if (separator < 1) throw Fault.bad();
        String position = cursor.substring(0, separator);
        byte[] expected =
                secrets.tag("page:" + scope, position).getBytes(StandardCharsets.US_ASCII);
        if (!MessageDigest.isEqual(
                expected, cursor.substring(separator + 1).getBytes(StandardCharsets.US_ASCII)))
            throw Fault.bad();
        return position;
    }

    public String cursor(String position, String scope) {
        return position + "." + secrets.tag("page:" + scope, position);
    }

    public Map<String, Object> page(
            List<Map<String, Object>> rows, String column, int size, String scope) {
        String next = null;
        if (rows.size() > size) {
            rows = new ArrayList<>(rows.subList(0, size));
            String last = rows.getLast().get(column).toString();
            next = cursor(last, scope);
        }
        return map("items", rows, "next_cursor", next);
    }
}
