package com.newpet.web;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.core.Fault;
import com.newpet.order.SupplementalPayments;
import com.newpet.order.SupplementalProof;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.core.env.Environment;
import org.springframework.core.env.Profiles;
import org.springframework.http.*;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation=Isolation.READ_COMMITTED)
class SupplementalPaymentsController {
    private final Sessions sessions;
    private final Traffic traffic;
    private final SupplementalPayments payments;
    private final SupplementalProof proof;
    private final boolean enabled;

    SupplementalPaymentsController(Sessions sessions,Traffic traffic,SupplementalPayments payments,
                                   SupplementalProof proof,Environment env) {
        this.sessions=sessions;this.traffic=traffic;this.payments=payments;this.proof=proof;
        enabled=env.acceptsProfiles(Profiles.of("local & !prod & !production"))
                && "local".equals(env.getProperty("newpet.auth.environment"))
                && env.getProperty("newpet.auth.mock-auth-enabled",Boolean.class,false)
                && env.getProperty("NEWPET_LOCAL_SUPPLEMENT_POSTING",Boolean.class,false);
    }

    @PostMapping("/staff/orders/{order}/settlements/{batch}/supplements")
    ResponseEntity<?> record(@PathVariable String order,@PathVariable String batch,
            @RequestHeader("Idempotency-Key") String key,@RequestBody JsonNode body,HttpServletRequest http) {
        if (!http.getParameterMap().isEmpty()) throw Fault.bad();
        order=id(order);batch=id(batch);
        var input=SupplementalPayments.parse(body,key);
        var auth=http.getHeader(HttpHeaders.AUTHORIZATION);
        var a=sessions.require(auth,http.getHeader("X-Miniapp-Client"),"staff",Sessions.Lock.NO_RENEWAL);
        // Do not accept forwarded-host claims. C2 receives only disposable loopback traffic.
        if (!enabled || !Set.of("127.0.0.1","::1","0:0:0:0:0:0:0:1").contains(http.getRemoteAddr()))
            throw Fault.unavailable();
        proof.requireSyntheticStaff(a,auth);
        traffic.limit("write-staff",a.user(),60,60,false);
        String request=RequestIdFilter.requestId(http);
        return ResponseEntity.status(201).cacheControl(CacheControl.noStore())
                .body(map("data",payments.record(a,order,batch,input,key,request),"request_id",request));
    }
}
