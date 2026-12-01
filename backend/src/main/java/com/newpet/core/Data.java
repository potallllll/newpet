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
                || node.textValue().isBlank()
                || node.textValue().codePointCount(0, node.textValue().length()) > max)
            throw Fault.bad();
        return node.textValue();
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
