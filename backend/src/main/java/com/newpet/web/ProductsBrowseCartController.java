package com.newpet.web;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Traffic;
import com.newpet.core.Fault;
import com.newpet.core.Pages;
import com.newpet.inventory.ProductsBrowseCart;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
@Transactional(isolation=Isolation.READ_COMMITTED)
class ProductsBrowseCartController {
    private final ProductsBrowseCart products;
    private final Sessions sessions;
    private final Traffic traffic;
    private final Pages pages;
    private final HttpServletRequest http;

    ProductsBrowseCartController(ProductsBrowseCart products, Sessions sessions, Traffic traffic,
                                 Pages pages, HttpServletRequest http) {
        this.products=products; this.sessions=sessions; this.traffic=traffic; this.pages=pages; this.http=http;
    }
    private String rid() { return RequestIdFilter.requestId(http); }
    private ResponseEntity<?> result(Object data) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(map("data",data,"request_id",rid()));
    }
    private String audience() {
        traffic.limit("public-ip",http.getRemoteAddr(),120,60,false);
        String hint=http.getHeader("X-Miniapp-Client");
        if(hint!=null && !Set.of("customer","staff").contains(hint)) throw Fault.bad();
        return hint==null?"public":hint;
    }
    private Sessions.Actor customer(boolean write) {
        var a=sessions.require(http.getHeader("Authorization"),http.getHeader("X-Miniapp-Client"),"customer",
                               write?Sessions.Lock.USER:Sessions.Lock.NONE);
        if(write) traffic.limit("write-customer",a.user(),60,60,false);
        return a;
    }
    private void query(String... allowed) {
        Set<String> keys=Set.of(allowed);
        http.getParameterMap().forEach((k,v)->{if(!keys.contains(k)||v.length!=1||v[0].isEmpty())throw Fault.bad();});
    }
    @GetMapping("/stores/{store}/products")
    ResponseEntity<?> list(@PathVariable String store, @RequestParam(required=false) String cursor,
            @RequestParam(required=false) Integer limit, @RequestParam(name="product_category_id",required=false) String category,
            @RequestParam(required=false) String q, @RequestParam(required=false) String recommended) {
        String aud=audience(); query("cursor","limit","q","product_category_id","recommended");
        if(q!=null && q.codePointCount(0,q.length())>96
                || recommended!=null && !Set.of("true","false").contains(recommended)) throw Fault.bad();
        return result(products.list(id(store),category==null?null:id(category),q,
                      recommended==null?null:Boolean.valueOf(recommended),cursor,pages.size(limit),aud));
    }
    @GetMapping("/stores/{store}/products/{product}")
    ResponseEntity<?> detail(@PathVariable String store,@PathVariable String product) {
        audience(); query(); return result(products.publicProduct(id(store),id(product)));
    }
    @GetMapping("/customer/stores/{store}/cart")
    ResponseEntity<?> cart(@PathVariable String store) {
        var a=customer(false); query(); return result(products.cart(a,id(store)));
    }
    @PutMapping("/customer/stores/{store}/cart")
    ResponseEntity<?> replace(@PathVariable String store,@RequestBody JsonNode input,
            @RequestHeader(name="Idempotency-Key",required=false) String key) {
        var a=customer(true); query(); return result(products.replace(a,id(store),input,key,rid()));
    }
}
