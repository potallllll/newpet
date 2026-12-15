package com.newpet.web;

import static com.newpet.core.Data.map;

import com.newpet.auth.Secrets;
import com.newpet.auth.Sessions;
import com.newpet.core.Fault;
import com.newpet.media.MediaIntentInput;
import com.newpet.media.ServicePhotoAccess;
import com.newpet.media.ServicePhotoCapability.SessionRef;
import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.util.Collections;
import java.util.HexFormat;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;

/**
 * Frozen HTTP mapping for isolated testing. Deliberately not a controller stereotype:
 * ONLY a test-source subclass is registered. A real adapter/registration requires
 * source and gateway approval; no profile/property makes this class live.
 */
@RequestMapping("/api/v1/media")
public abstract class MediaRoutes {
    private static final String CLIENT = "X-Miniapp-Client";
    private static final String KEY = "Idempotency-Key";
    private final Sessions sessions;
    private final ServicePhotoAccess media;

    protected MediaRoutes(Sessions sessions, ServicePhotoAccess media) {
        this.sessions = sessions;
        this.media = media;
    }

    @PostMapping("/upload-intents")
    public ResponseEntity<?> createMediaUploadIntent(HttpServletRequest request) {
        var caller = caller(request);
        String key = single(request, KEY);
        requireNoQuery(request);
        byte[] bytes;
        try {
            var type = MediaType.parseMediaType(request.getContentType());
            if (!"application".equalsIgnoreCase(type.getType()) || !"json".equalsIgnoreCase(type.getSubtype()))
                throw Fault.bad();
            bytes = request.getInputStream().readNBytes(MediaIntentInput.MAX_JSON_BYTES + 1);
        } catch (IOException | IllegalArgumentException failure) {
            throw Fault.bad();
        }
        var result = media.create(caller.actor(), caller.ref(), MediaIntentInput.parse(bytes), key);
        return response(request, 201, map("media_id", result.id(),
                "upload_url", result.capability().url().toASCIIString(),
                "expires_at", result.capability().expiresAt().toString()));
    }

    @PostMapping("/{media_id}/complete")
    public ResponseEntity<?> completeMediaUpload(HttpServletRequest request, @PathVariable("media_id") String id) {
        var caller = caller(request);
        requireEmpty(request);
        media.complete(caller.actor(), caller.ref(), id, single(request, KEY));
        return response(request, 200, map("acknowledged", true));
    }

    @GetMapping("/{media_id}/download")
    public ResponseEntity<?> getAuthorizedMediaDownload(HttpServletRequest request,
                                                       @PathVariable("media_id") String id) {
        // Spring MVC would otherwise execute a GET handler for HEAD as well.
        if (!"GET".equals(request.getMethod())) throw new Fault(405, "INVALID_REQUEST");
        var caller = caller(request);
        requireEmpty(request);
        var result = media.download(caller.actor(), caller.ref(), id);
        return response(request, 200, map("download_url", result.url().toASCIIString(),
                "expires_at", result.expiresAt().toString()));
    }

    private record Caller(Sessions.Actor actor, SessionRef ref) {}

    private Caller caller(HttpServletRequest request) {
        String auth = single(request, HttpHeaders.AUTHORIZATION);
        var actor = sessions.require(auth, single(request, CLIENT), null, Sessions.Lock.NO_RENEWAL);
        // Sessions verified the exact bearer syntax and session before use.
        // Only the digest reaches the isolated authority; headers never supply an AppID.
        return new Caller(actor, new SessionRef(HexFormat.of().formatHex(Secrets.digest(auth.substring(7)))));
    }

    private static String single(HttpServletRequest request, String name) {
        var values = Collections.list(request.getHeaders(name));
        if (values.size() > 1) throw Fault.bad();
        return values.isEmpty() ? null : values.getFirst();
    }

    private static void requireNoQuery(HttpServletRequest request) {
        if (request.getQueryString() != null) throw Fault.bad();
    }

    private static void requireEmpty(HttpServletRequest request) {
        requireNoQuery(request);
        try {
            if (request.getInputStream().read() != -1) throw Fault.bad();
        } catch (IOException failure) {
            throw Fault.bad();
        }
    }

    private static ResponseEntity<?> response(HttpServletRequest request, int status, Object data) {
        return ResponseEntity.status(status).cacheControl(CacheControl.noStore())
                .body(map("data", data, "request_id", RequestIdFilter.requestId(request)));
    }
}
