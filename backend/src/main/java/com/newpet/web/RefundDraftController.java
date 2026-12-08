package com.newpet.web;

import static com.newpet.core.Data.*;
import static com.newpet.order.RefundDrafts.Action.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.core.Fault;
import com.newpet.order.ConsumptionRefunds;
import com.newpet.order.RefundDrafts;
import com.newpet.order.RefundSummaries;
import com.newpet.wallet.RechargeRefunds;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.core.env.Environment;
import org.springframework.core.env.Profiles;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation=Isolation.READ_COMMITTED)
class RefundDraftController {
    private static final String SETTLEMENT="/staff/orders/{order}/settlements/{settlement}";
    private static final String RECHARGE="/staff/customers/{customer}/recharges/{rechargeId}";
    private static final String DRAFTS=SETTLEMENT+"/refund-requests";
    private final HttpServletRequest http;
    private final Sessions sessions;
    private final Traffic traffic;
    private final RefundDrafts drafts;
    private final ConsumptionRefunds consumption;
    private final RechargeRefunds recharge;
    private final RefundSummaries summaries;
    private final boolean readsOpen,writesOpen;

    RefundDraftController(HttpServletRequest http,Sessions sessions,Traffic traffic,RefundDrafts drafts,
                          ConsumptionRefunds consumption,RechargeRefunds recharge,RefundSummaries summaries,
                          Environment env) {
        this.http=http; this.sessions=sessions; this.traffic=traffic; this.drafts=drafts;
        this.consumption=consumption; this.recharge=recharge; this.summaries=summaries;
        boolean syntheticLocal=env.getProperty("newpet.auth.mock-auth-enabled",Boolean.class,false)
                && "local".equals(env.getProperty("newpet.auth.environment"))
                && env.acceptsProfiles(Profiles.of("local & !prod & !production"));
        this.readsOpen=syntheticLocal
                && env.getProperty("NEWPET_WALLET_LOCAL_REFUND_READS_ENABLED",Boolean.class,false);
        this.writesOpen=syntheticLocal
                && env.getProperty("NEWPET_WALLET_LOCAL_REFUNDS_ENABLED",Boolean.class,false);
    }

    private Sessions.Actor staff(boolean writing) {
        boolean activeWrite=writing&&writesOpen;
        var actor=sessions.require(http.getHeader(HttpHeaders.AUTHORIZATION),http.getHeader("X-Miniapp-Client"),
                "staff",activeWrite?Sessions.Lock.NONE:Sessions.Lock.NO_RENEWAL);
        if (activeWrite) traffic.limit("write-staff",actor.user(),60,60,false);
        return actor;
    }

    private void query(String... keys) {
        var allowed=Set.of(keys);
        http.getParameterMap().forEach((name,values)->{
            if (!allowed.contains(name)||values.length!=1||values[0].isBlank()) throw Fault.bad();
        });
    }

    private String requestId() { return RequestIdFilter.requestId(http); }
    private ResponseEntity<?> result(int status,Object data) {
        return ResponseEntity.status(status).cacheControl(CacheControl.noStore())
                .body(map("data",data,"request_id",requestId()));
    }

    @GetMapping(DRAFTS)
    ResponseEntity<?> getCurrentRefundRequest(@PathVariable String order,@PathVariable String settlement) {
        query(); order=id(order); settlement=id(settlement);
        var actor=staff(false);
        if (!readsOpen) {
            drafts.scope(actor,order,settlement,null);
            throw Fault.unavailable();
        }
        return result(200,drafts.current(actor.store(),order,settlement));
    }

    // Each projection uses one repeatable SQL view of versions and financial facts. Session and
    // membership checks retain C1's shared/no-renewal behavior; no business rows are write-locked.
    @GetMapping(SETTLEMENT+"/refund-summary")
    @Transactional(isolation=Isolation.REPEATABLE_READ)
    ResponseEntity<?> getStaffSettlementRefundSummary(@PathVariable String order,@PathVariable String settlement) {
        query(); order=id(order); settlement=id(settlement);
        var actor=staff(false);
        if (!readsOpen) {
            summaries.scopeSettlement(actor,order,settlement);
            throw Fault.unavailable();
        }
        return result(200,summaries.settlement(actor,order,settlement));
    }

    @GetMapping(RECHARGE+"/refund-summary")
    @Transactional(isolation=Isolation.REPEATABLE_READ)
    ResponseEntity<?> getStaffRechargeRefundSummary(@PathVariable String customer,@PathVariable String rechargeId,
            @RequestParam(required=false) String cursor,@RequestParam(required=false) Integer limit) {
        query("cursor","limit"); customer=id(customer); rechargeId=id(rechargeId);
        if (limit!=null&&(limit<1||limit>50)||cursor!=null&&cursor.length()>2048) throw Fault.bad();
        var actor=staff(false);
        if (!readsOpen) {
            summaries.scopeRecharge(actor,customer,rechargeId);
            throw Fault.unavailable();
        }
        return result(200,summaries.recharge(actor,customer,rechargeId,cursor,limit));
    }

    private ResponseEntity<?> draft(RefundDrafts.Action action,String order,String settlement,String draft,
                                    JsonNode body,String key,int status) {
        query(); order=id(order); settlement=id(settlement); draft=draft==null?null:id(draft);
        drafts.format(action,body,key);
        var actor=staff(true);
        if (!writesOpen) {
            drafts.scope(actor,order,settlement,draft);
            throw Fault.unavailable();
        }
        return result(status,drafts.write(action,actor,order,settlement,draft,body,key,requestId()));
    }

    @PostMapping(DRAFTS)
    ResponseEntity<?> createRefundRequest(@PathVariable String order,@PathVariable String settlement,
                                          @RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key) {
        return draft(CREATE,order,settlement,null,body,key,201);
    }

    @PutMapping(DRAFTS+"/{draft}")
    ResponseEntity<?> editRefundRequest(@PathVariable String order,@PathVariable String settlement,
                                        @PathVariable String draft,@RequestBody JsonNode body,
                                        @RequestHeader("Idempotency-Key") String key) {
        return draft(EDIT,order,settlement,draft,body,key,200);
    }

    @PostMapping(DRAFTS+"/{draft}/close")
    ResponseEntity<?> closeRefundRequest(@PathVariable String order,@PathVariable String settlement,
                                         @PathVariable String draft,@RequestBody JsonNode body,
                                         @RequestHeader("Idempotency-Key") String key) {
        return draft(CLOSE,order,settlement,draft,body,key,200);
    }

    @PostMapping(DRAFTS+"/{draft}/confirm")
    ResponseEntity<?> confirmConsumptionRefund(@PathVariable String order,@PathVariable String settlement,
                                               @PathVariable String draft,@RequestBody JsonNode body,
                                               @RequestHeader("Idempotency-Key") String key) {
        query(); order=id(order); settlement=id(settlement); draft=id(draft);
        return result(201,consumption.confirm(staff(true),order,settlement,draft,body,key,requestId(),writesOpen));
    }

    @PostMapping(RECHARGE+"/refunds")
    ResponseEntity<?> recordRechargeRefund(@PathVariable String customer,@PathVariable String rechargeId,
                                           @RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key) {
        query(); customer=id(customer); rechargeId=id(rechargeId);
        return result(201,recharge.record(staff(true),customer,rechargeId,body,key,requestId(),writesOpen));
    }
}
