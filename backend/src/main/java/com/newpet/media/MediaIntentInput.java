package com.newpet.media;

import com.fasterxml.jackson.core.JsonFactory;
import com.fasterxml.jackson.core.StreamReadConstraints;
import com.fasterxml.jackson.core.StreamReadFeature;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.ObjectReader;
import com.newpet.core.Fault;
import java.io.IOException;
import java.util.Set;

/** Owns the frozen MediaIntentInput shape without changing the global JSON mapper. */
public record MediaIntentInput(Purpose purpose, Mime mime, int size) {
    public static final int MAX_JSON_BYTES = 4096;
    private static final Set<String> FIELDS = Set.of("media_purpose", "mime_type", "size_bytes");
    private static final ObjectReader READER = new ObjectMapper(JsonFactory.builder()
            .enable(StreamReadFeature.STRICT_DUPLICATE_DETECTION)
            .disable(StreamReadFeature.INCLUDE_SOURCE_IN_LOCATION)
            .streamReadConstraints(StreamReadConstraints.builder()
                    .maxNestingDepth(3).maxStringLength(512).maxNumberLength(128).build())
            .build()).readerFor(JsonNode.class)
            .with(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .with(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS);

    public enum Purpose {
        OWNER_PET("owner_pet"), SERVICE_PHOTO("service_photo"), BOARDING_CARE("boarding_care"),
        BOARDING_HEALTH("boarding_health"), INTAKE_DOCUMENT("intake_document"),
        STORE_FRONT("store_front"), BUSINESS_LICENSE("business_license"), PRODUCT_IMAGE("product_image");

        private final String value;

        Purpose(String value) { this.value = value; }

        private static Purpose parse(JsonNode node) {
            if (!node.isTextual()) throw Fault.bad();
            for (var p : values()) if (p.value.equals(node.textValue())) return p;
            throw Fault.bad();
        }
    }

    public enum Mime {
        JPEG("image/jpeg"), PNG("image/png"), WEBP("image/webp");

        private final String value;

        Mime(String value) { this.value = value; }

        private static Mime parse(JsonNode node) {
            if (!node.isTextual()) throw Fault.bad();
            for (var m : values()) if (m.value.equals(node.textValue())) return m;
            throw Fault.bad();
        }
    }

    public MediaIntentInput {
        if (purpose == null || mime == null || size <= 0) throw Fault.bad();
        if (purpose == Purpose.STORE_FRONT && (size > 3 * 1024 * 1024 || mime == Mime.WEBP)
                || purpose == Purpose.BUSINESS_LICENSE && (size > 10 * 1024 * 1024 || mime == Mime.WEBP))
            throw Fault.bad();
    }

    public static MediaIntentInput parse(byte[] bytes) {
        if (bytes == null || bytes.length == 0 || bytes.length > MAX_JSON_BYTES) throw Fault.bad();
        try {
            JsonNode node = READER.readValue(bytes);
            if (node == null || !node.isObject() || node.size() != FIELDS.size()
                    || !FIELDS.stream().allMatch(node::hasNonNull)) throw Fault.bad();
            JsonNode size = node.get("size_bytes");
            if (!size.isNumber()) throw Fault.bad();
            // Match JSON Schema's mathematical integer, without string coercion
            // or accepting a rounded decimal as an integer.
            return new MediaIntentInput(Purpose.parse(node.get("media_purpose")),
                    Mime.parse(node.get("mime_type")), size.decimalValue().intValueExact());
        } catch (IOException | ArithmeticException | NumberFormatException failure) {
            throw Fault.bad();
        }
    }
}
