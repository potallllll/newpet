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
        if (cursor == null) return "0";
        if (cursor.length() > 2048) throw Fault.bad();
        String[] parts = cursor.split("\\.", -1);
        if (parts.length != 2) throw Fault.bad();
        byte[] expected =
                secrets.tag("page:" + scope, parts[0]).getBytes(StandardCharsets.US_ASCII);
        if (!MessageDigest.isEqual(expected, parts[1].getBytes(StandardCharsets.US_ASCII)))
            throw Fault.bad();
        return id(parts[0]);
    }

    public Map<String, Object> page(
            List<Map<String, Object>> rows, String column, int size, String scope) {
        String next = null;
        if (rows.size() > size) {
            rows = new ArrayList<>(rows.subList(0, size));
            String last = rows.getLast().get(column).toString();
            next = last + "." + secrets.tag("page:" + scope, last);
        }
        return map("items", rows, "next_cursor", next);
    }
}
