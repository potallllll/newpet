package com.newpet.web;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.core.*;
import com.newpet.coupon.Coupons;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation=Isolation.READ_COMMITTED)
class CouponController {
    private final Coupons coupons;
    private final Sessions sessions;
    private final Pages pages;
    private final Traffic traffic;
    private final HttpServletRequest http;
    CouponController(Coupons coupons,Sessions sessions,Pages pages,Traffic traffic,HttpServletRequest http){
        this.coupons=coupons;this.sessions=sessions;this.pages=pages;this.traffic=traffic;this.http=http;
    }
    private Sessions.Actor actor(String audience){
        return sessions.require(http.getHeader(HttpHeaders.AUTHORIZATION),http.getHeader("X-Miniapp-Client"),audience);
    }
    private String rid(){return RequestIdFilter.requestId(http);}
    private ResponseEntity<?> reply(int code,Object data){
        return ResponseEntity.status(code).cacheControl(CacheControl.noStore()).body(map("data",data,"request_id",rid()));
    }
    private void query(String... names){
        var allowed=Set.of(names);
        http.getParameterMap().forEach((k,v)->{if(!allowed.contains(k)||v.length!=1||v[0].isBlank())throw Fault.bad();});
    }
    private Sessions.Actor writer(){
        var a=actor("staff");query();traffic.limit("write-staff",a.user(),60,60,false);return a;
    }
    @PostMapping("/owner/coupon-templates")
    ResponseEntity<?> create(@RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key){
        return reply(201,coupons.saveTemplate(writer(),null,body,key,rid()));
    }
    @PutMapping("/owner/coupon-templates/{template}")
    ResponseEntity<?> update(@PathVariable String template,@RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key){
        return reply(200,coupons.saveTemplate(writer(),id(template),body,key,rid()));
    }
    @GetMapping("/staff/coupon-templates")
    ResponseEntity<?> templates(@RequestParam(name="template_state",required=false) String state,
                                @RequestParam(required=false) String cursor,@RequestParam(required=false) Integer limit){
        var a=actor("staff");query("template_state","cursor","limit");
        return reply(200,coupons.templates(a,state,cursor,pages.size(limit)));
    }
    @PostMapping("/staff/customers/{customer}/coupons/grants")
    ResponseEntity<?> grant(@PathVariable String customer,@RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key){
        return reply(201,coupons.grant(writer(),id(customer),body,key,rid()));
    }
    @PostMapping("/staff/customers/{customer}/coupons/removals")
    ResponseEntity<?> remove(@PathVariable String customer,@RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key){
        return reply(200,coupons.remove(writer(),id(customer),body,key,rid()));
    }
    @GetMapping("/staff/customers/{customer}/coupons")
    ResponseEntity<?> staff(@PathVariable String customer,@RequestParam(required=false) String cursor,@RequestParam(required=false) Integer limit){
        var a=actor("staff");query("cursor","limit");return reply(200,coupons.staff(a,id(customer),cursor,pages.size(limit)));
    }
    @GetMapping("/customer/stores/{store}/coupons")
    ResponseEntity<?> own(@PathVariable String store,@RequestParam(required=false) String cursor,@RequestParam(required=false) Integer limit){
        var a=actor("customer");query("cursor","limit");return reply(200,coupons.own(a,id(store),cursor,pages.size(limit)));
    }
}
