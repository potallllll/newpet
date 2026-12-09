package com.newpet.web;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import com.newpet.order.Performance;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation=Isolation.READ_COMMITTED)
class PerformanceController {
    private final Performance service;
    private final Sessions sessions;
    private final Traffic traffic;
    private final Pages pages;
    private final HttpServletRequest http;
    PerformanceController(Performance service, Sessions sessions, Traffic traffic, Pages pages, HttpServletRequest http) {
        this.service=service; this.sessions=sessions; this.traffic=traffic; this.pages=pages; this.http=http;
    }
    private Sessions.Actor actor() {
        return sessions.require(http.getHeader(HttpHeaders.AUTHORIZATION),http.getHeader("X-Miniapp-Client"),"staff");
    }
    private void query(String... fields) {
        var allowed=Set.of(fields);
        http.getParameterMap().forEach((k,v)->{ if (!allowed.contains(k)||v.length!=1||v[0].isBlank()) throw Fault.bad(); });
    }
    private String q(String name){return http.getParameter(name);}
    private ResponseEntity<?> reply(Object data) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(map("data",data,"request_id",RequestIdFilter.requestId(http)));
    }

    @GetMapping("/staff/performance/me")
    ResponseEntity<?> mine(){
        var a=actor(); query("date_from","date_to");
        return reply(service.totals(a,false,null,q("date_from"),q("date_to")));
    }

    @GetMapping("/owner/performance")
    ResponseEntity<?> store(){
        var a=actor(); query("date_from","date_to","staff_id");
        return reply(service.totals(a,true,q("staff_id"),q("date_from"),q("date_to")));
    }

    @GetMapping("/staff/performance/me/orders")
    ResponseEntity<?> orders(@RequestParam(required=false) Integer limit){
        var a=actor(); query("date_from","date_to","order_type","customer_id","customer_mobile","cursor","limit");
        return reply(service.ownOrders(a,q("date_from"),q("date_to"),q("order_type"),q("customer_id"),
                q("customer_mobile"),q("cursor"),pages.size(limit)));
    }

    @PatchMapping("/staff/orders/{order}/performance-attribution")
    ResponseEntity<?> change(@PathVariable String order,@RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key){
        var a=actor(); query(); traffic.limit("write-staff",a.user(),60,60,false);
        return reply(service.change(a,id(order),body,key,RequestIdFilter.requestId(http)));
    }

    @PostMapping(value="/staff/orders/{order}/performance-attribution",headers="X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> changeFromMiniapp(@PathVariable String order,@RequestBody JsonNode body,
                                        @RequestHeader("Idempotency-Key") String key) {
        if (!java.util.Collections.list(http.getHeaders("X-HTTP-Method-Override")).equals(java.util.List.of("PATCH")))
            throw Fault.bad();
        return change(order,body,key);
    }
}
