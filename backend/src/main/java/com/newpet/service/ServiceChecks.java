package com.newpet.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.core.Fault;
import static com.newpet.core.Data.*;
import java.util.*;

final class ServiceChecks {
    static final List<String> PARTS = List.of("skin", "ears", "eyes", "mouth", "nails", "coat");

    record Photo(String group, String stage, String asset) {
        String slot() {
            return group + ":" + stage;
        }
    }

    static void before(JsonNode check, String serviceType) {
        before(check, serviceType, false);
    }

    static void before(JsonNode check, String serviceType, boolean stopping) {
        if (check == null || !check.isObject()) throw required();
        boolean care = "other".equals(serviceType);
        List<String> parts = care ? List.of("general") : PARTS;
        var allowed = new ArrayList<>(parts);
        allowed.add("check_kind");
        allowed.add("owner_decision");
        fields(check, allowed.toArray(String[]::new));
        if (check.path("check_kind").isNull()) throw Fault.bad();
        if (!(care ? "independent_care" : "wash_groom").equals(check.path("check_kind").asText()))
            throw required();
        boolean needsDecision = false;
        for (String part : parts) {
            var entry = check.path(part);
            if (entry.isNull() || entry.path("result").isNull()) throw Fault.bad();
            if (!entry.isObject()) throw required();
            fields(entry, "result", "note", "tags");
            String result = entry.path("result").asText("");
            if (!Set.of("no_obvious_issue", "abnormal", "unable_to_check").contains(result))
                throw required();
            if (!result.equals("no_obvious_issue")) {
                needsDecision = true;
                if (!entry.path("note").isTextual() || blankText(entry.get("note").asText()))
                    throw required();
            }
            if (entry.hasNonNull("note")) text(entry, "note", 500);
            if (entry.hasNonNull("tags")) {
                var tags = entry.get("tags");
                if (!tags.isArray() || tags.size() > 12) throw Fault.bad();
                for (var tag : tags) {
                    if (!tag.isTextual()
                            || tag.asText().isEmpty()
                            || tag.asText().codePointCount(0, tag.asText().length()) > 48)
                        throw Fault.bad();
                }
            }
        }
        if ((stopping || needsDecision || check.hasNonNull("owner_decision"))
                && !(stopping ? "stop" : "continue").equals(check.path("owner_decision").asText())) throw required();
    }

    static Fault required() {
        return new Fault(422, "CHECK_REQUIRED");
    }

    static List<Photo> photos(JsonNode media) {
        if (media == null || media.isNull()) return List.of();
        if (!media.isArray() || media.size() > 14) throw Fault.bad();
        var slots = new HashSet<String>();
        var assets = new HashSet<String>();
        var photos = new ArrayList<Photo>();
        for (var item : media) {
            fields(item, "comparison_group", "media_stage", "media_asset_ref");
            var photo =
                    new Photo(
                            text(item, "comparison_group", 16),
                            text(item, "media_stage", 8),
                            id(text(item, "media_asset_ref", 191)));
            if (!(PARTS.contains(photo.group()) || "full_body".equals(photo.group()))
                    || !Set.of("before", "after").contains(photo.stage())
                    || !slots.add(photo.slot())
                    || !assets.add(photo.asset())) throw Fault.bad();
            photos.add(photo);
        }
        photos.sort(Comparator.comparing(Photo::asset));
        return photos;
    }
}
