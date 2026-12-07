package com.newpet.web;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.inventory.SaleInventory;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/staff/products")
@Transactional(isolation=Isolation.READ_COMMITTED)
class InventoryAdjustController {
    private final Sessions sessions;
    private final Traffic traffic;
    private final SaleInventory inventory;
    InventoryAdjustController(Sessions sessions,Traffic traffic,SaleInventory inventory) {
        this.sessions=sessions; this.traffic=traffic; this.inventory=inventory;
    }
    @PostMapping("/{sku}/inventory-adjustments")
    ResponseEntity<?> adjust(@PathVariable String sku,@RequestHeader("Idempotency-Key") String key,
                             @RequestBody JsonNode body,HttpServletRequest http) {
        var actor=sessions.require(http.getHeader(HttpHeaders.AUTHORIZATION),http.getHeader("X-Miniapp-Client"),"staff");
        traffic.limit("write-staff",actor.user(),60,60,false);
        String requestId=RequestIdFilter.requestId(http);
        var response=inventory.adjust(actor,id(sku),body,key,requestId);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(map("data",response,"request_id",requestId));
    }
}
