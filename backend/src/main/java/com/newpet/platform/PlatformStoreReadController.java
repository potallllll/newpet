package com.newpet.platform;

import com.newpet.core.Fault;
import jakarta.servlet.http.Cookie;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.env.Environment;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

/** Disabled together with the independent platform admin controller. No write mappings. */
@RestController
@RequestMapping("/api/v1/admin/stores")
@ConditionalOnProperty(name = "newpet.platform.web.enabled", havingValue = "true")
public class PlatformStoreReadController {
    private final String origin;
    private final PlatformStoreRead service;

    PlatformStoreReadController(PlatformStoreRead service, Environment env) {
        this.service = service;
        this.origin = env.getRequiredProperty("newpet.platform.web.origin");
    }

    @GetMapping
    public ResponseEntity<?> list(@RequestParam(required=false) String query,
                                  @RequestParam(required=false) String status,
                                  @RequestParam(required=false) String cursor,
                                  @RequestParam(required=false) Integer limit,
                                  HttpServletRequest request) {
        parameters(request,Set.of("query","status","cursor","limit"));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
            .body(service.list(platformToken(request),query,status,cursor,limit));
    }

    @GetMapping("/{storeId}/profile")
    public ResponseEntity<?> detail(@PathVariable String storeId,HttpServletRequest request) {
        parameters(request,Set.of());
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
            .body(service.detail(platformToken(request),storeId));
    }

    private static void parameters(HttpServletRequest request,Set<String> allowed) {
        request.getParameterMap().forEach((key,values)->{if(!allowed.contains(key)||values.length!=1)throw Fault.bad();});
    }

    private String platformToken(HttpServletRequest request) {
        // Match the currently approved independent-cookie contract. This stays local until auth
        // review is complete; a shared request-auth adapter can then be evaluated.
        if (request.getHeader("Origin") != null && !origin.equals(request.getHeader("Origin")))
            throw new Fault(403,"PLATFORM_ORIGIN_FORBIDDEN");
        String token = null;
        Cookie[] cookies = request.getCookies();
        if (cookies != null) for (Cookie c : cookies) if ("__Host-newpet-platform".equals(c.getName())) {
            if (token != null) throw new Fault(401,"PLATFORM_AUTH_REQUIRED");
            token = c.getValue();
        }
        return token;
    }
}
