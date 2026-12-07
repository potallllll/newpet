package com.newpet.web;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Sessions.Actor;
import com.newpet.auth.Traffic;
import com.newpet.boarding.*;
import com.newpet.core.Pages;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation = Isolation.READ_COMMITTED)
class BoardingController {
    private final HttpServletRequest http;
    private final Sessions sessions;
    private final Traffic traffic;
    private final Pages pages;
    private final BoardingViews views;
    private final BoardingAdmission admission;
    private final BoardingCheckout checkout;
    private final BoardingCareActions care;

    BoardingController(HttpServletRequest http,Sessions sessions,Traffic traffic,Pages pages,BoardingViews views,
                       BoardingAdmission admission,BoardingCheckout checkout,BoardingCareActions care) {
        this.http=http; this.sessions=sessions; this.traffic=traffic; this.pages=pages; this.views=views;
        this.admission=admission; this.checkout=checkout; this.care=care;
    }

    private String requestId() { return RequestIdFilter.requestId(http); }
    private Actor actor(String role) {
        return sessions.require(http.getHeader(HttpHeaders.AUTHORIZATION),http.getHeader("X-Miniapp-Client"),role);
    }
    private Actor writer() {
        var a=actor("staff");
        traffic.limit("write-staff",a.user(),60,60,false);
        return a;
    }
    private ResponseEntity<?> result(int code,Object data) {
        return ResponseEntity.status(code).cacheControl(CacheControl.noStore()).body(map("data",data,"request_id",requestId()));
    }

    @GetMapping("/staff/boardings")
    ResponseEntity<?> listStaffBoarding(@RequestParam(required=false) String view,@RequestParam(required=false) String cursor,
                                       @RequestParam(required=false) Integer limit) {
        return result(200,views.list(actor("staff").store(),null,view,cursor,pages.size(limit)));
    }
    @GetMapping("/staff/boardings/{boarding}")
    ResponseEntity<?> getStaffBoarding(@PathVariable String boarding) {
        return result(200,views.detail(actor("staff").store(),id(boarding),null));
    }
    @PostMapping("/staff/boarding-orders")
    ResponseEntity<?> createBoardingOrder(@RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key) {
        return result(201,admission.create(writer(),body,key,requestId()));
    }
    @PatchMapping("/staff/boardings/{boarding}/daily-rate")
    ResponseEntity<?> correctBoardingRate(@PathVariable String boarding,@RequestBody JsonNode body,
                                         @RequestHeader("Idempotency-Key") String key) {
        return result(200,checkout.rate(writer(),id(boarding),body,key,requestId()));
    }
    @PostMapping(value="/staff/boardings/{boarding}/daily-rate",headers="X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> correctBoardingRateFromMiniapp(@PathVariable String boarding,@RequestBody JsonNode body,
                                                    @RequestHeader("Idempotency-Key") String key) {
        return correctBoardingRate(boarding,body,key);
    }
    @PostMapping("/staff/boardings/{boarding}/care-events")
    ResponseEntity<?> recordBoardingCare(@PathVariable String boarding,@RequestBody JsonNode body,
                                        @RequestHeader("Idempotency-Key") String key) {
        return result(201,care.save(writer(),id(boarding),null,body,key,requestId()));
    }
    @PutMapping("/staff/boardings/{boarding}/care-events/{event}")
    ResponseEntity<?> editBoardingCare(@PathVariable String boarding,@PathVariable String event,@RequestBody JsonNode body,
                                      @RequestHeader("Idempotency-Key") String key) {
        return result(200,care.save(writer(),id(boarding),id(event),body,key,requestId()));
    }
    @PostMapping("/staff/orders/{order}/boarding-checkouts")
    ResponseEntity<?> confirmBoardingCheckout(@PathVariable String order,@RequestBody JsonNode body,
                                             @RequestHeader("Idempotency-Key") String key) {
        return result(201,checkout.checkout(writer(),id(order),null,body,key,requestId()));
    }
    @PatchMapping("/staff/orders/{order}/settlements/{settlement}/boarding-times")
    ResponseEntity<?> correctBoardingCheckoutTimes(@PathVariable String order,@PathVariable String settlement,
                                                  @RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key) {
        return result(200,checkout.checkout(writer(),id(order),id(settlement),body,key,requestId()));
    }
    @PostMapping(value="/staff/orders/{order}/settlements/{settlement}/boarding-times",headers="X-HTTP-Method-Override=PATCH")
    ResponseEntity<?> correctBoardingCheckoutTimesFromMiniapp(@PathVariable String order,@PathVariable String settlement,
                                                            @RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key) {
        return correctBoardingCheckoutTimes(order,settlement,body,key);
    }
    @GetMapping("/customer/stores/{store}/boardings")
    ResponseEntity<?> listOwnBoardings(@PathVariable String store,@RequestParam(required=false) String cursor,
                                      @RequestParam(required=false) Integer limit) {
        return result(200,views.list(id(store),actor("customer").user(),null,cursor,pages.size(limit)));
    }
    @GetMapping("/customer/stores/{store}/boardings/{boarding}")
    ResponseEntity<?> getOwnBoarding(@PathVariable String store,@PathVariable String boarding) {
        return result(200,views.detail(id(store),id(boarding),actor("customer").user()));
    }
}
