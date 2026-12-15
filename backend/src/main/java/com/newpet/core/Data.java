package com.newpet.core;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.*;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import java.sql.*;
import java.time.*;
import java.util.*;

@Component
public class Data {
    final JdbcTemplate jdbc;
    final ObjectMapper json;

    Data(JdbcTemplate jdbc, ObjectMapper json) {
        this.jdbc = jdbc;
        this.json = json;
    }

    public List<Map<String, Object>> rows(String sql, Object... args) {
        return jdbc.query(
                sql,
                (rs, n) -> {
                    var row = new LinkedHashMap<String, Object>();
                    var meta = rs.getMetaData();
                    for (int i = 1; i <= meta.getColumnCount(); i++) {
                        String key = meta.getColumnLabel(i);
                        Object value = rs.getObject(i);
                        if (value != null && meta.getColumnType(i) == Types.TIMESTAMP)
                            value =
                                    rs.getObject(i, LocalDateTime.class)
                                            .toInstant(ZoneOffset.UTC)
                                            .toString();
                        row.put(key, value);
                    }
                    return row;
                },
                args);
    }

    public Map<String, Object> one(String sql, Object... args) {
        return rows(sql, args).stream().findFirst().orElseThrow(Fault::missing);
    }

    public int write(String sql, Object... args) {
        return jdbc.update(sql, args);
    }

    public String lastId() {
        return jdbc.queryForObject("SELECT LAST_INSERT_ID()", String.class);
    }

    public Instant now() {
        return jdbc.queryForObject("SELECT UTC_TIMESTAMP(3)", LocalDateTime.class)
                .toInstant(ZoneOffset.UTC);
    }

    public static LocalDateTime utc(Instant at) {
        return LocalDateTime.ofInstant(at, ZoneOffset.UTC);
    }

    public String encode(Object value) {
        try {
            return json.writeValueAsString(value);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException(e);
        }
    }

    public String requestJson(JsonNode node) {
        try {
            return json.writer()
                    .with(
                            com.fasterxml.jackson.databind.cfg.JsonNodeFeature
                                    .WRITE_PROPERTIES_SORTED)
                    .writeValueAsString(node);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException(e);
        }
    }

    public JsonNode decode(Object value) {
        try {
            return json.readTree(value.toString());
        } catch (JsonProcessingException e) {
            throw new IllegalStateException(e);
        }
    }

    public static Map<String, Object> map(Object... pairs) {
        var result = new LinkedHashMap<String, Object>();
        for (int i = 0; i < pairs.length; i += 2) result.put((String) pairs[i], pairs[i + 1]);
        return result;
    }

    public static void fields(JsonNode input, String... names) {
        if (input == null || !input.isObject()) throw Fault.bad();
        var allowed = Set.of(names);
        input.fieldNames()
                .forEachRemaining(
                        key -> {
                            if (!allowed.contains(key)) throw Fault.bad();
                        });
    }

    public static String text(JsonNode input, String key, int max) {
        var node = input.path(key);
        if (!node.isTextual()
                || blankText(node.textValue())
                || node.textValue().codePointCount(0, node.textValue().length()) > max)
            throw Fault.bad();
        return node.textValue();
    }

    public static String version(JsonNode input, String property) {
        return id(text(input, property, 20));
    }

    public static String reason(JsonNode input, String name) {
        if (!input.hasNonNull(name)) return null;
        var value = input.get(name);
        if (!value.isTextual()
                || value.textValue().codePointCount(0, value.textValue().length()) > 255)
            throw Fault.bad();
        // strip() alone misses non-breaking spaces, NEL and the BOM trimmed by miniapp clients.
        // Limit this rule to reason fields. Tokens and proofs retain their exact original bytes.
        String text = value.textValue();
        int start = 0, end = text.length();
        while (start < end && padding(text.charAt(start))) start++;
        while (end > start && padding(text.charAt(end - 1))) end--;
        return start == end ? null : text.substring(start, end);
    }

    // Validate blank-only input without trimming identifiers, credentials or raw content.
    public static boolean blankText(String text) {
        for (int i = 0; i < text.length(); i++) if (!padding(text.charAt(i))) return false;
        return true;
    }

    private static boolean padding(char c) {
        return Character.isWhitespace(c) || Character.isSpaceChar(c) || c == 0x85 || c == 0xfeff;
    }

    public static String requiredReason(JsonNode input, String name) {
        String value = reason(input, name);
        if (value == null) throw Fault.bad();
        return value;
    }

    public static java.math.BigDecimal positiveMoney(JsonNode input, String name) {
        var amount = money(input, name);
        if (amount.signum() <= 0) throw Fault.bad();
        return amount;
    }

    public static java.math.BigDecimal money(JsonNode input, String name) {
        String value = text(input, name, 20);
        if (!value.matches("(0|[1-9][0-9]{0,16})\\.[0-9]{2}")) throw Fault.bad();
        return new java.math.BigDecimal(value);
    }

    public static String id(String id) {
        if (id == null
                || !id.matches("[1-9][0-9]{0,19}")
                || new java.math.BigInteger(id).bitLength() > 64) throw Fault.bad();
        return id;
    }

    public static Instant instant(String value) {
        try {
            return OffsetDateTime.parse(value)
                    .toInstant()
                    .truncatedTo(java.time.temporal.ChronoUnit.MILLIS);
        } catch (DateTimeException e) {
            throw Fault.bad();
        }
    }

    public static LocalDate date(String value) {
        try {
            return LocalDate.parse(value);
        } catch (DateTimeException e) {
            throw Fault.bad();
        }
    }

    public static String code(JsonNode body, String name) {
        fields(body, name);
        String value = text(body, name, 256);
        if (!value.matches("\\S+")) throw Fault.bad();
        return value;
    }
}
