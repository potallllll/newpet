package com.newpet.web;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.appointment.AppointmentViews;
import com.newpet.appointment.Appointments;
import com.newpet.auth.Authentication;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.catalog.Directory;
import com.newpet.core.Fault;
import com.newpet.core.Pages;

import jakarta.servlet.http.HttpServletRequest;

import org.springframework.http.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
class K2Controller {
    private final Authentication auth;
    private final Sessions sessions;
    private final Directory directory;
    private final Appointments appointments;
    private final AppointmentViews views;
    private final Pages pages;
    private final Traffic traffic;
    private final HttpServletRequest request;

    K2Controller(
            Authentication auth,
            Sessions sessions,
            Directory directory,
            Appointments appointments,
            AppointmentViews views,
            Pages pages,
            Traffic traffic,
            HttpServletRequest request) {
        this.auth = auth;
        this.sessions = sessions;
        this.directory = directory;
        this.appointments = appointments;
        this.views = views;
        this.pages = pages;
        this.traffic = traffic;
        this.request = request;
    }

    private String requestId() {
        return RequestIdFilter.requestId(request);
    }

    private String client() {
        return request.getHeader("X-Miniapp-Client");
    }

    private String authorization() {
        return request.getHeader("Authorization");
    }

    private Sessions.Actor actor(String role) {
        return sessions.require(authorization(), client(), role);
    }

    private Sessions.Actor writer(String role) {
        var actor = actor(role);
        traffic.limit("write-" + role, actor.user(), 60, 60, false);
        return actor;
    }

    private String publicAudience() {
        traffic.limit("public-ip", request.getRemoteAddr(), 120, 60, false);
        String audience = client();
        if (audience == null) return "public";
        if (!audience.equals("customer") && !audience.equals("staff")) throw Fault.bad();
        return audience;
    }

    private ResponseEntity<?> result(int status, Object body) {
        return ResponseEntity.status(status)
                .cacheControl(CacheControl.noStore())
                .body(map("data", body, "request_id", requestId()));
    }

    @PostMapping("/auth/wechat/exchange")
    ResponseEntity<?> exchange(
            @RequestHeader("X-Miniapp-Client") String audience, @RequestBody JsonNode body) {
        return result(
                200, auth.exchange(audience, code(body, "wx_login_code"), request.getRemoteAddr()));
    }

    @PostMapping("/auth/wechat/phone")
    ResponseEntity<?> phone(@RequestBody JsonNode body) {
        return result(
                200,
                auth.phone(
                        authorization(),
                        code(body, "wx_phone_code"),
                        request.getRemoteAddr(),
                        client(),
                        requestId()));
    }

    @GetMapping("/auth/session")
    @Transactional
    ResponseEntity<?> session() {
        return result(200, actor(null).context());
    }

    @GetMapping("/stores")
    ResponseEntity<?> stores(
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return result(200, directory.stores(cursor, pages.size(limit), publicAudience()));
    }

    @GetMapping("/stores/{store}")
    ResponseEntity<?> store(@PathVariable String store) {
        publicAudience();
        return result(200, directory.store(id(store)));
    }

    @GetMapping("/stores/{store}/appointment-services")
    @Transactional(readOnly = true)
    ResponseEntity<?> services(
            @PathVariable String store,
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return result(
                200, directory.services(id(store), cursor, pages.size(limit), publicAudience()));
    }

    @GetMapping("/customer/pets")
    @Transactional
    ResponseEntity<?> pets(
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return result(200, directory.pets(actor("customer"), cursor, pages.size(limit)));
    }

    @PostMapping("/customer/pets")
    @Transactional
    ResponseEntity<?> pet(
            @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return result(201, directory.createPet(writer("customer"), body, key, requestId()));
    }

    @PostMapping("/customer/stores/{store}/appointments")
    @Transactional
    ResponseEntity<?> submit(
            @PathVariable String store,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return result(
                201, appointments.submit(writer("customer"), id(store), body, key, requestId()));
    }

    @GetMapping("/customer/stores/{store}/appointments/{id}")
    @Transactional
    ResponseEntity<?> own(@PathVariable String store, @PathVariable String id) {
        return result(
                200, views.detail(id(store), id(id), actor("customer").user(), "customerDetail"));
    }

    @GetMapping("/staff/appointments")
    @Transactional
    ResponseEntity<?> queue(
            @RequestParam(defaultValue = "pending") String view,
            @RequestParam(required = false) String business_date,
            @RequestParam(required = false) String appointment_type,
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return result(
                200,
                views.list(
                        actor("staff"),
                        view,
                        business_date,
                        appointment_type,
                        cursor,
                        pages.size(limit)));
    }

    @GetMapping("/staff/appointments/{id}")
    @Transactional
    ResponseEntity<?> detail(@PathVariable String id) {
        return result(200, views.detail(actor("staff").store(), id(id), null, "staffDetail"));
    }

    @PostMapping("/staff/appointments/{id}/confirm")
    @Transactional
    ResponseEntity<?> confirm(
            @PathVariable String id,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return result(200, appointments.confirm(writer("staff"), id(id), body, key, requestId()));
    }
}
