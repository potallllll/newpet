package com.newpet.web;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.*;
import com.newpet.core.*;
import com.newpet.wallet.Wallets;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.env.Environment;
import org.springframework.core.env.Profiles;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation=Isolation.READ_COMMITTED)
class WalletController {
    private final Wallets wallets;
    private final Sessions sessions;
    private final Pages pages;
    private final Traffic traffic;
    private final HttpServletRequest http;
    private final boolean writeOpen;
    WalletController(Wallets wallets,Sessions sessions,Pages pages,Traffic traffic,HttpServletRequest http,
                     Environment environment,@Value("${NEWPET_WALLET_LOCAL_RECHARGE_ENABLED:false}") boolean enabled,
                     @Value("${newpet.auth.environment:unconfigured}") String authEnvironment) {
        this.wallets=wallets;this.sessions=sessions;this.pages=pages;this.traffic=traffic;this.http=http;
        // Local acceptance only until the original-recharge refund lifecycle is delivered.
        this.writeOpen=enabled&&"local".equals(authEnvironment)
                &&environment.acceptsProfiles(Profiles.of("local & !prod & !production"));
    }
    private Sessions.Actor actor(String aud) {
        return sessions.require(http.getHeader(HttpHeaders.AUTHORIZATION),http.getHeader("X-Miniapp-Client"),aud);
    }
    private String rid(){return RequestIdFilter.requestId(http);}
    private ResponseEntity<?> reply(int status,Object data) {
        return ResponseEntity.status(status).cacheControl(CacheControl.noStore()).body(map("data",data,"request_id",rid()));
    }
    private void query(String... names){
        var allowed=Set.of(names);
        http.getParameterMap().forEach((k,v)->{if(!allowed.contains(k)||v.length!=1||v[0].isBlank())throw Fault.bad();});
    }

    @GetMapping("/customer/stores/{store}/wallet")
    ResponseEntity<?> own(@PathVariable String store){var a=actor("customer");query();return reply(200,wallets.own(a,id(store)));}

    @GetMapping("/customer/stores/{store}/wallet/ledger")
    ResponseEntity<?> ledger(@PathVariable String store,@RequestParam(required=false) String cursor,@RequestParam(required=false) Integer limit){
        var a=actor("customer");query("cursor","limit");return reply(200,wallets.ledger(a,id(store),cursor,pages.size(limit)));
    }

    @GetMapping("/staff/customers/{customer}/wallet")
    ResponseEntity<?> staff(@PathVariable String customer){var a=actor("staff");query();return reply(200,wallets.staff(a,id(customer)));}

    @GetMapping("/staff/recharges")
    ResponseEntity<?> list(@RequestParam(name="customer_id",required=false) String customer,
                           @RequestParam(name="customer_mobile",required=false) String mobile,
                           @RequestParam(name="date_from",required=false) String from,@RequestParam(name="date_to",required=false) String to,
                           @RequestParam(required=false) String cursor,@RequestParam(required=false) Integer limit){
        var a=actor("staff");query("customer_id","customer_mobile","date_from","date_to","cursor","limit");
        return reply(200,wallets.list(a,customer==null?null:id(customer),mobile,from,to,cursor,pages.size(limit)));
    }

    @PostMapping("/staff/customers/{customer}/recharges")
    ResponseEntity<?> recharge(@PathVariable String customer,@RequestBody JsonNode body,@RequestHeader("Idempotency-Key") String key){
        var a=actor("staff");query();traffic.limit("write-staff",a.user(),60,60,false);
        return reply(201,wallets.recharge(a,id(customer),body,key,rid(),writeOpen));
    }
}
