package com.newpet.platform;

import static com.newpet.core.Data.fields;
import static com.newpet.core.Data.text;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.core.Fault;
import com.newpet.web.RequestIdFilter;
import jakarta.servlet.http.Cookie;
import jakarta.servlet.http.HttpServletRequest;
import java.net.URI;
import java.time.Duration;
import java.util.Map;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.env.Environment;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/admin")
@ConditionalOnProperty(name = "newpet.platform.web.enabled", havingValue = "true")
public class PlatformAdminController {
    private static final String COOKIE = "__Host-newpet-platform";
    private final PlatformAdminAuth auth;
    private final String origin;

    PlatformAdminController(PlatformAdminAuth auth, Environment env) {
        this.auth = auth;
        String configured = env.getRequiredProperty("newpet.platform.web.origin");
        URI uri = URI.create(configured);
        if (uri.getHost() == null || uri.getUserInfo() != null || !uri.getRawPath().isEmpty()
                || uri.getRawQuery() != null || uri.getRawFragment() != null
                || !"https".equals(uri.getScheme())) throw new IllegalArgumentException("Platform origin must be an exact HTTPS origin");
        this.origin = configured;
    }

    @PostMapping(value="/login", consumes=MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<?> login(@RequestBody JsonNode body, HttpServletRequest req) {
        sameOrigin(req);
        fields(body, "login_name", "password");
        return result(auth.login(raw(body,"login_name"), raw(body,"password"), req.getRemoteAddr(), RequestIdFilter.requestId(req)));
    }

    @GetMapping("/session")
    public ResponseEntity<?> session(HttpServletRequest req) {
        if (req.getHeader("Origin") != null) sameOrigin(req);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(auth.session(token(req)));
    }

    @PatchMapping(value="/profile", consumes=MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<?> profile(@RequestBody JsonNode body, HttpServletRequest req) {
        sameOrigin(req);
        fields(body, "display_name", "login_name", "current_password");
        return result(auth.changeProfile(token(req), text(body,"display_name",100), text(body,"login_name",64),
                raw(body,"current_password"), RequestIdFilter.requestId(req)));
    }

    @PostMapping(value="/password", consumes=MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<?> password(@RequestBody JsonNode body, HttpServletRequest req) {
        sameOrigin(req);
        fields(body, "current_password", "new_password");
        return result(auth.changePassword(token(req), raw(body,"current_password"), raw(body,"new_password"), RequestIdFilter.requestId(req)));
    }

    @PostMapping("/logout")
    public ResponseEntity<?> logout(HttpServletRequest req) {
        sameOrigin(req);
        auth.logout(token(req), RequestIdFilter.requestId(req));
        return ResponseEntity.noContent().cacheControl(CacheControl.noStore())
                .header(HttpHeaders.SET_COOKIE, cookie("", Duration.ZERO)).build();
    }

    private void sameOrigin(HttpServletRequest req) {
        if (!origin.equals(req.getHeader("Origin"))) throw new Fault(403, "PLATFORM_ORIGIN_FORBIDDEN");
    }

    private static String raw(JsonNode body, String key) {
        var node = body.path(key);
        return node.isTextual() ? node.textValue() : null;
    }

    private static String token(HttpServletRequest req) {
        if (req.getCookies() == null) return null;
        String found = null;
        for (Cookie c : req.getCookies()) if (COOKIE.equals(c.getName())) {
            if (found != null) throw new Fault(401,"PLATFORM_AUTH_REQUIRED");
            found = c.getValue();
        }
        return found;
    }

    private static String cookie(String token, Duration age) {
        return ResponseCookie.from(COOKIE, token).path("/").secure(true).httpOnly(true)
                .sameSite("Strict").maxAge(age).build().toString();
    }

    private static ResponseEntity<?> result(PlatformAdminAuth.Login result) {
        var builder = ResponseEntity.ok().cacheControl(CacheControl.noStore());
        if (result.token() != null) builder.header(HttpHeaders.SET_COOKIE, cookie(result.token(), Duration.ofHours(8)));
        return builder.body(result.profile());
    }
}
