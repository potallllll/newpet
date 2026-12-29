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
import com.newpet.order.InitialPayments;
import com.newpet.order.OrderViews;
import com.newpet.service.AppointmentConversion;
import com.newpet.service.ServiceRecords;

import jakarta.servlet.http.HttpServletRequest;
import java.util.List;

import org.springframework.http.*;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
class K2Controller {
    private final OrderViews orders;
    private final InitialPayments payments;
    private final AppointmentConversion conversions;
    private final ServiceRecords services;
    private final Authentication auth;
    private final Sessions sessions;
    private final Directory directory;
    private final Appointments appointments;
    private final AppointmentViews views;
    private final Pages pages;
    private final Traffic traffic;
    private final HttpServletRequest request;

    K2Controller(
            OrderViews orders,
            InitialPayments payments,
            AppointmentConversion conversions,
            ServiceRecords services,
            Authentication auth,
            Sessions sessions,
            Directory directory,
            Appointments appointments,
            AppointmentViews views,
            Pages pages,
            Traffic traffic,
            HttpServletRequest request) {
        this.orders = orders;
        this.payments = payments;
        this.conversions = conversions;
        this.services = services;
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
        return writer(role, Sessions.Lock.NONE);
    }

    private Sessions.Actor writer(String role, Sessions.Lock lock) {
        var actor = sessions.require(authorization(), client(), role, lock);
        traffic.limit("write-" + role, actor.user(), 60, 60, false);
        return actor;
    }

    private Sessions.Actor paymentActor(boolean writable) {
        if(writable) return writer("staff");
        var a=sessions.require(authorization(),client(),"staff",Sessions.Lock.NO_RENEWAL);
        traffic.limit("write-staff",a.user(),60,60,false);
        return a;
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

    @PostMapping("/auth/wechat/enter-phone")
    ResponseEntity<?> enterPhone(@RequestBody JsonNode body) {
        fields(body,"mobile");
        return result(200,auth.enterPhone(authorization(),text(body,"mobile",14),request.getRemoteAddr(),client(),requestId()));
    }

    @PostMapping("/auth/wechat/verify-entered-phone")
    ResponseEntity<?> verifyEntered(@RequestBody JsonNode body) {
        return result(200,auth.verifyEnteredPhone(authorization(),code(body,"wx_phone_code"),request.getRemoteAddr(),client(),requestId()));
    }

    @PostMapping("/auth/session/switch")
    @Transactional
    ResponseEntity<?> switchContext(@RequestBody JsonNode body) {
        com.newpet.core.Data.fields(body, "target_context");
        return result(200, sessions.switchContext(authorization(), client(), com.newpet.core.Data.text(body,"target_context",8)));
    }

    @GetMapping("/auth/session")
    @Transactional
    ResponseEntity<?> session() {
        return result(200, sessions.currentContext(authorization(), client()));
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

    // APP-02: serialize a customer's first binding from authentication, as in cart/order writes.
    // Unrelated newcomers must not hold conflicting range locks on missing store_customer rows.
    @PostMapping("/customer/stores/{store}/appointments")
    @Transactional(isolation = Isolation.READ_COMMITTED)
    ResponseEntity<?> submit(
            @PathVariable String store,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return result(
                201,
                appointments.submit(
                        writer("customer", Sessions.Lock.USER), id(store), body, key, requestId()));
    }

    @GetMapping("/customer/stores/{store}/appointments/{id}")
    @Transactional
    ResponseEntity<?> own(@PathVariable String store, @PathVariable String id) {
        return appointmentDetail(id(store), id(id), actor("customer").user());
    }

    private ResponseEntity<?> appointmentDetail(String store, String id, String owner) {
        var data = views.detail(store, id, owner, owner == null ? "staffDetail" : "customerDetail");
        return linkedDetail(data, services.appointmentLinks(store, id, owner));
    }

    private ResponseEntity<?> linkedDetail(Object data, List<String> links) {
        var response = ResponseEntity.ok().cacheControl(CacheControl.noStore());
        if (!links.isEmpty()) response.header(HttpHeaders.LINK, String.join(", ", links));
        return response.body(map("data", data, "request_id", requestId()));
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
        return appointmentDetail(actor("staff").store(), id(id), null);
    }

    @PostMapping("/staff/appointments/{id}/confirm")
    @Transactional
    ResponseEntity<?> confirm(
            @PathVariable String id,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return result(200, appointments.confirm(writer("staff"), id(id), body, key, requestId()));
    }

    @PostMapping("/staff/appointments/{id}/convert")
    @Transactional(isolation = Isolation.READ_COMMITTED)
    ResponseEntity<?> convert(
            @PathVariable String id,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return result(201, conversions.convert(writer("staff"), id(id), body, key, requestId()));
    }

    @GetMapping("/staff/service-records/{id}")
    @Transactional
    ResponseEntity<?> service(@PathVariable String id) {
        return result(200, services.staff(actor("staff").store(), id(id)));
    }

    @GetMapping("/customer/stores/{store}/service-records/{id}")
    @Transactional
    ResponseEntity<?> ownService(@PathVariable String store, @PathVariable String id) {
        return result(200, services.own(actor("customer").user(), id(store), id(id)));
    }

    @PostMapping("/staff/service-records/{id}/start")
    @Transactional(isolation = Isolation.READ_COMMITTED)
    ResponseEntity<?> start(
            @PathVariable String id,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return result(
                200, services.transition(writer("staff"), id(id), body, key, requestId(), true));
    }

    @PostMapping("/staff/service-records/{id}/complete")
    @Transactional(isolation = Isolation.READ_COMMITTED)
    ResponseEntity<?> complete(
            @PathVariable String id,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return result(
                200, services.transition(writer("staff"), id(id), body, key, requestId(), false));
    }

    @GetMapping("/staff/orders/{order}")
    @Transactional
    ResponseEntity<?> staffOrder(@PathVariable String order) {
        return result(200, orders.staffDetail(actor("staff").store(), id(order)));
    }

    @GetMapping("/staff/orders/{order}/settlements/{settlement}")
    @Transactional
    ResponseEntity<?> settlement(@PathVariable String order, @PathVariable String settlement) {
        return result(
                200, orders.staffSettlement(actor("staff").store(), id(order), id(settlement)));
    }

    @PostMapping("/staff/orders/{order}/settlements/{settlement}/payments")
    @Transactional(isolation = Isolation.READ_COMMITTED)
    ResponseEntity<?> pay(
            @PathVariable String order,
            @PathVariable String settlement,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        InitialPayments.PaymentInput parsed;
        String orderId,settlementId;
        try {
            orderId=id(order);settlementId=id(settlement);
            parsed=InitialPayments.parse(body,key);
        } catch(Fault invalid) {
            // Malformed calls still need a valid active staff identity, but never renew it.
            paymentActor(false);
            throw invalid;
        }
        return result(201,payments.record(paymentActor(payments.writeAllowed(parsed)),orderId,settlementId,parsed,key,requestId()));
    }

    @PostMapping("/staff/orders/{order}/settlements/{settlement}/waive")
    @Transactional(isolation = Isolation.READ_COMMITTED)
    ResponseEntity<?> waive(
            @PathVariable String order,
            @PathVariable String settlement,
            @RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key) {
        return result(200, payments.waive(writer("staff"), id(order), id(settlement), body, key, requestId()));
    }

    @GetMapping("/customer/stores/{store}/orders")
    @Transactional
    ResponseEntity<?> ownOrders(
            @PathVariable String store,
            @RequestParam(required = false) String order_type,
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) Integer limit) {
        return result(
                200,
                orders.list(
                        actor("customer").user(),
                        id(store),
                        order_type,
                        cursor,
                        pages.size(limit)));
    }

    @GetMapping("/customer/stores/{store}/orders/{order}")
    @Transactional
    ResponseEntity<?> ownOrder(@PathVariable String store, @PathVariable String order) {
        String storeId = id(store), orderId = id(order), owner = actor("customer").user();
        var data = orders.detail(storeId, orderId, owner);
        return linkedDetail(data, services.orderLinks(storeId, orderId, owner));
    }
}
