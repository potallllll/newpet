package com.newpet.web;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import com.newpet.order.SettlementCoupons;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

/** Local-only foundation; no collection, redemption, waiver or supplement is authorized by this switch. */
@RestController
@Profile("local & !prod & !production")
@ConditionalOnProperty(name="newpet.coupon-foundation.enabled",havingValue="true")
@RequestMapping("/api/v1/staff/orders/{order}/settlements/{settlement}")
@Transactional(isolation=Isolation.READ_COMMITTED)
class SettlementCouponsController {
    private final HttpServletRequest http; private final Sessions sessions; private final Traffic traffic;
    private final Pages pages; private final SettlementCoupons coupons;
    SettlementCouponsController(HttpServletRequest http,Sessions sessions,Traffic traffic,Pages pages,SettlementCoupons coupons){
        this.http=http;this.sessions=sessions;this.traffic=traffic;this.pages=pages;this.coupons=coupons;
    }
    private Sessions.Actor actor(boolean write,String... names){
        var a=sessions.require(http.getHeader(HttpHeaders.AUTHORIZATION),http.getHeader("X-Miniapp-Client"),"staff");
        var allowed=Set.of(names);
        http.getParameterMap().forEach((k,v)->{if(!allowed.contains(k)||v.length!=1||v[0].isBlank())throw Fault.bad();});
        if(write) traffic.limit("write-staff",a.user(),60,60,false);
        return a;
    }
    private String rid(){return RequestIdFilter.requestId(http);}
    private ResponseEntity<?> reply(Object data){return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(map("data",data,"request_id",rid()));}
    @GetMapping("/available-coupons")
    ResponseEntity<?> list(@PathVariable String order,@PathVariable String settlement,@RequestParam(required=false) String cursor,
            @RequestParam(required=false) Integer limit){
        return reply(coupons.list(actor(false,"cursor","limit"),id(order),id(settlement),cursor,pages.size(limit)));
    }
    @PutMapping("/coupon-lock")
    ResponseEntity<?> lock(@PathVariable String order,@PathVariable String settlement,@RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key){
        return reply(coupons.lock(actor(true),id(order),id(settlement),body,key,rid()));
    }
    @PostMapping("/release-coupon-lock")
    ResponseEntity<?> release(@PathVariable String order,@PathVariable String settlement,@RequestBody JsonNode body,
            @RequestHeader("Idempotency-Key") String key){
        return reply(coupons.release(actor(true),id(order),id(settlement),body,key,rid()));
    }
}
