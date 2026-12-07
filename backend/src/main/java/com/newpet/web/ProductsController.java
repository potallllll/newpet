package com.newpet.web;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions;
import com.newpet.auth.Sessions.Actor;
import com.newpet.auth.Traffic;
import com.newpet.core.*;
import com.newpet.inventory.ProductCatalog;
import com.newpet.inventory.StockIntakes;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Set;
import org.springframework.http.*;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/staff")
@Transactional(isolation = Isolation.READ_COMMITTED)
class ProductsController {
    private final HttpServletRequest http;
    private final Sessions sessions;
    private final Traffic traffic;
    private final Pages pages;
    private final ProductCatalog catalog;
    private final StockIntakes intakes;

    ProductsController(HttpServletRequest http, Sessions sessions, Traffic traffic, Pages pages,
                       ProductCatalog catalog, StockIntakes intakes) {
        this.http = http; this.sessions = sessions; this.traffic = traffic;
        this.pages = pages; this.catalog = catalog; this.intakes = intakes;
    }
    private Actor staff() {
        return sessions.require(http.getHeader(HttpHeaders.AUTHORIZATION), http.getHeader("X-Miniapp-Client"), "staff");
    }
    private Actor writer() {
        var actor = staff(); traffic.limit("write-staff",actor.user(),60,60,false); return actor;
    }
    private void query(String... names) {
        var fields=Set.of(names);
        http.getParameterMap().forEach((k,v)->{ if(!fields.contains(k)||v.length!=1||v[0].isEmpty()) throw Fault.bad(); });
    }
    private String rid() { return RequestIdFilter.requestId(http); }
    private ResponseEntity<?> response(int status, Object value) {
        return ResponseEntity.status(status).cacheControl(CacheControl.noStore()).body(map("data",value,"request_id",rid()));
    }
    private ResponseEntity<?> deleted() { return ResponseEntity.noContent().cacheControl(CacheControl.noStore()).build(); }

    @GetMapping("/product-categories")
    ResponseEntity<?> categories(@RequestParam(required=false) String cursor,@RequestParam(required=false) Integer limit) {
        var a=staff(); query("cursor","limit"); return response(200,catalog.categories(a.store(),cursor,pages.size(limit)));
    }
    @PostMapping("/product-categories")
    ResponseEntity<?> createCategory(@RequestBody JsonNode input,@RequestHeader("Idempotency-Key") String key) {
        return response(201,catalog.saveCategory(writer(),null,input,key,rid()));
    }
    @PutMapping("/product-categories/{category}")
    ResponseEntity<?> editCategory(@PathVariable String category,@RequestBody JsonNode input,@RequestHeader("Idempotency-Key") String key) {
        return response(200,catalog.saveCategory(writer(),id(category),input,key,rid()));
    }
    @DeleteMapping("/product-categories/{category}")
    ResponseEntity<?> removeCategory(@PathVariable String category,@RequestHeader("Idempotency-Key") String key,
                                     @RequestBody(required=false) JsonNode body) {
        if(body!=null) throw Fault.bad();
        catalog.removeCategory(writer(),id(category),key,rid()); return deleted();
    }
    @GetMapping("/products")
    ResponseEntity<?> products(@RequestParam(required=false) String q,@RequestParam(name="product_enabled",required=false) String enabled,
                               @RequestParam(required=false) String cursor,@RequestParam(required=false) Integer limit) {
        var a=staff(); query("q","product_enabled","cursor","limit");
        if(q!=null && q.codePointCount(0,q.length())>96 || enabled!=null && !Set.of("true","false").contains(enabled)) throw Fault.bad();
        return response(200,catalog.products(a.store(),q, enabled==null ? null : Boolean.valueOf(enabled),cursor,pages.size(limit)));
    }
    @PostMapping("/products")
    ResponseEntity<?> createProduct(@RequestBody JsonNode input,@RequestHeader("Idempotency-Key") String key) {
        return response(201,catalog.saveProduct(writer(),null,input,key,rid()));
    }
    @PutMapping("/products/{sku}")
    ResponseEntity<?> updateProduct(@PathVariable String sku,@RequestBody JsonNode input,@RequestHeader("Idempotency-Key") String key) {
        return response(200,catalog.saveProduct(writer(),id(sku),input,key,rid()));
    }
    @DeleteMapping("/products/{sku}")
    ResponseEntity<?> deleteProduct(@PathVariable String sku,@RequestHeader("Idempotency-Key") String key,
                                    @RequestHeader("If-Match") String match,@RequestBody(required=false) JsonNode body) {
        if(body!=null || !match.matches("\"[1-9][0-9]{0,19}\"")) throw Fault.bad();
        catalog.deleteProduct(writer(),id(sku),id(match.substring(1,match.length()-1)),key,rid()); return deleted();
    }
    @GetMapping("/stock-intakes")
    ResponseEntity<?> history(@RequestParam(required=false) String cursor,@RequestParam(required=false) Integer limit) {
        var a=staff(); query("cursor","limit"); return response(200,intakes.history(a.store(),cursor,pages.size(limit)));
    }
    @PostMapping("/stock-intakes")
    ResponseEntity<?> start(@RequestBody JsonNode input,@RequestHeader("Idempotency-Key") String key) {
        return response(201,intakes.start(writer(),input,key,rid()));
    }
    @GetMapping("/stock-intakes/{intake}")
    ResponseEntity<?> intake(@PathVariable String intake) {
        var a=staff(); query(); return response(200,intakes.detail(a.store(),id(intake)));
    }
    @PostMapping("/stock-intakes/{intake}/post")
    ResponseEntity<?> post(@PathVariable String intake,@RequestBody JsonNode input,@RequestHeader("Idempotency-Key") String key) {
        return response(200,intakes.post(writer(),id(intake),input,key,rid()));
    }
}
