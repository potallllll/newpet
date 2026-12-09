package com.newpet.web;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.order.ProductOrders;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation = Isolation.READ_COMMITTED)
class ProductOrdersController {
    private final HttpServletRequest request;
    private final Sessions sessions;
    private final Traffic traffic;
    private final ProductOrders orders;

    ProductOrdersController(HttpServletRequest request, Sessions sessions, Traffic traffic, ProductOrders orders) {
        this.request = request;
        this.sessions = sessions;
        this.traffic = traffic;
        this.orders = orders;
    }

    private String rid() {
        return RequestIdFilter.requestId(request);
    }

    private ResponseEntity<?> send(int status, Object data) {
        return ResponseEntity.status(status).cacheControl(CacheControl.noStore()).body(map("data", data, "request_id", rid()));
    }

    private Sessions.Actor writer(String audience) {
        return writer(audience, "customer".equals(audience) ? Sessions.Lock.USER : Sessions.Lock.NONE);
    }

    private Sessions.Actor writer(String audience, Sessions.Lock lock) {
        var actor = sessions.require(request.getHeader(HttpHeaders.AUTHORIZATION), request.getHeader("X-Miniapp-Client"),
                audience, lock);
        traffic.limit("write-" + audience, actor.user(), 60, 60, false);
        return actor;
    }

    @PostMapping("/customer/stores/{store}/product-requests")
    ResponseEntity<?> submit(@PathVariable String store, @RequestBody JsonNode body,
                             @RequestHeader("Idempotency-Key") String key) {
        return send(201, orders.submit(writer("customer"), id(store), body, key, rid()));
    }

    @PostMapping("/customer/stores/{store}/boardings/{boarding}/product-requests")
    ResponseEntity<?> submitBoardingSnack(@PathVariable String store, @PathVariable String boarding,
                                         @RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        // Unlike a generic product request, this action never creates a first-use binding.
        // Its authoritative store/customer/pet ownership reads need only shared locks.
        return send(201, orders.submitBoardingSnack(writer("customer", Sessions.Lock.NONE),
                id(store), id(boarding), body, key, rid()));
    }

    @PostMapping("/staff/product-orders")
    ResponseEntity<?> counter(@RequestBody JsonNode body, @RequestHeader("Idempotency-Key") String key) {
        return send(201, orders.counter(writer("staff"), body, key, rid()));
    }

    @PostMapping("/staff/product-orders/{order}/confirm")
    ResponseEntity<?> confirm(@PathVariable String order, @RequestBody JsonNode body,
                              @RequestHeader("Idempotency-Key") String key) {
        return send(200, orders.confirm(writer("staff"), id(order), body, key, rid()));
    }

    @PatchMapping("/staff/product-orders/{order}/items")
    ResponseEntity<?> edit(@PathVariable String order, @RequestBody JsonNode body,
                           @RequestHeader("Idempotency-Key") String key) {
        return send(200, orders.edit(writer("staff"), id(order), body, key, rid()));
    }

    @PostMapping(value = "/staff/product-orders/{order}/items", headers = "X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> editFromMiniapp(@PathVariable String order, @RequestBody JsonNode body,
                                     @RequestHeader("Idempotency-Key") String key) {
        return edit(order, body, key);
    }

    @PostMapping("/staff/product-orders/{order}/cancel")
    ResponseEntity<?> cancel(@PathVariable String order, @RequestBody JsonNode body,
                             @RequestHeader("Idempotency-Key") String key) {
        return send(200, orders.cancel(writer("staff"), id(order), body, key, rid()));
    }

    @PostMapping("/staff/product-orders/{order}/returns")
    ResponseEntity<?> recordReturn(@PathVariable String order, @RequestBody JsonNode body,
                                   @RequestHeader("Idempotency-Key") String key) {
        return send(201, orders.recordReturn(writer("staff"), id(order), body, key, rid()));
    }
}
