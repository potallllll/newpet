package com.newpet.web;

import static com.newpet.core.Data.id;
import static com.newpet.core.Data.map;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.core.Fault;
import com.newpet.coupon.LocalOrdinaryInvites;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.context.annotation.Conditional;
import com.newpet.coupon.InviteCandidateGate;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

/** Native handlers for the isolated candidate; no handler registered without the shared isolated-test gate. */
@Conditional(InviteCandidateGate.class)
@RestController
@RequestMapping("/api/v1")
@Transactional(isolation=Isolation.READ_COMMITTED)
class LocalOrdinaryInvitesController {
    private final LocalOrdinaryInvites invites;
    private final Sessions sessions;
    private final Traffic traffic;
    private final HttpServletRequest request;
    LocalOrdinaryInvitesController(LocalOrdinaryInvites invites,Sessions sessions,Traffic traffic,HttpServletRequest request){
        this.invites=invites;this.sessions=sessions;this.traffic=traffic;this.request=request;
    }
    private Sessions.Actor actor(String audience){
        var a=sessions.require(request.getHeader(HttpHeaders.AUTHORIZATION),request.getHeader("X-Miniapp-Client"),audience);
        if(!request.getParameterMap().isEmpty())throw Fault.bad();
        traffic.limit("write-"+audience,a.user(),60,60,false);return a;
    }
    private String rid(){return RequestIdFilter.requestId(request);}
    private ResponseEntity<?> reply(Object value){
        return ResponseEntity.status(201).cacheControl(CacheControl.noStore()).body(map("data",value,"request_id",rid()));
    }
    @PostMapping("/owner/invite-codes")
    ResponseEntity<?> create(@RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key){
        return reply(invites.create(actor("staff"),body,key,rid()));
    }
    @PostMapping("/customer/stores/{store}/invite-codes/redeem")
    ResponseEntity<?> redeem(@PathVariable String store,@RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key){
        var a=actor("customer");return reply(invites.redeem(a,id(store),body,key,rid()));
    }
}
