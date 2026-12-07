package com.newpet.web;

import static com.newpet.core.Data.map;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import com.newpet.message.Messages;

import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation = Isolation.READ_COMMITTED)
class MessagesController {
    private final HttpServletRequest request;
    private final Sessions sessions;
    private final Messages messages;
    private final Pages pages;
    private final Traffic traffic;

    MessagesController(HttpServletRequest request, Sessions sessions, Messages messages, Pages pages, Traffic traffic) {
        this.request = request;
        this.sessions = sessions;
        this.messages = messages;
        this.pages = pages;
        this.traffic = traffic;
    }

    private Sessions.Actor actor() {
        return sessions.require(request.getHeader(HttpHeaders.AUTHORIZATION), request.getHeader("X-Miniapp-Client"), null);
    }

    private ResponseEntity<?> response(Object result) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(map("data", result, "request_id", RequestIdFilter.requestId(request)));
    }

    private void query(String... allowed) {
        var fields = Set.of(allowed);
        request.getParameterMap().forEach((key, values) -> {
            if (!fields.contains(key) || values.length != 1 || values[0].isBlank()) throw Fault.bad();
        });
    }

    @GetMapping("/messages")
    ResponseEntity<?> list(@RequestParam(name = "store_id", required = false) String store,
                           @RequestParam(required = false) String cursor,
                           @RequestParam(required = false) Integer limit,
                           @RequestParam(name = "unread_only", required = false) String unread,
                           @RequestParam(name = "message_priority", required = false) String priority) {
        var actor = actor();
        query("store_id", "cursor", "limit", "unread_only", "message_priority");
        if (unread != null && !Set.of("true", "false").contains(unread)) throw Fault.bad();
        return response(messages.list(actor, store, "true".equals(unread), priority, cursor, pages.size(limit)));
    }

    @PostMapping("/messages/{message_id}/read")
    ResponseEntity<?> read(@PathVariable("message_id") String id,
                           @RequestParam(name = "store_id", required = false) String store,
                           @RequestHeader(name = "Idempotency-Key") String key,
                           @RequestBody(required = false) JsonNode body) {
        var actor = actor();
        query("store_id");
        if (body != null) throw Fault.bad();
        traffic.limit("write-" + actor.audience(), actor.user(), 60, 60, false);
        return response(messages.read(actor, store, id, key, RequestIdFilter.requestId(request)));
    }
}
