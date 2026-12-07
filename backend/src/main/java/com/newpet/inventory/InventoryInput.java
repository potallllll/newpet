package com.newpet.inventory;

import static com.newpet.core.Data.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.core.Fault;
import java.math.BigDecimal;
import java.util.*;

final class InventoryInput {
    private InventoryInput() {}
    static final Comparator<String> IDS = Comparator.comparingInt(String::length).thenComparing(Comparator.naturalOrder());
    static final Fault state() { return new Fault(409,"STATE_CONFLICT"); }
    static void versionMatches(String expected, Object actual) {
        if (!expected.equals(actual)) throw new Fault(409,"VERSION_CONFLICT");
    }
    static int integer(JsonNode body,String name,int min) {
        JsonNode n=body.path(name);
        if (!n.isIntegralNumber() || !n.canConvertToInt() || n.intValue()<min) throw Fault.bad();
        return n.intValue();
    }
    static Boolean flag(JsonNode body,String name) {
        if(!body.has(name)) return null;
        var n=body.get(name); if(!n.isBoolean()) throw Fault.bad(); return n.booleanValue();
    }
    static List<String> refs(JsonNode body,String name) {
        if(!body.has(name)) return null;
        var n=body.get(name);
        if(!n.isArray() || n.size()>20) throw Fault.bad();
        var result=new LinkedHashSet<String>();
        for(var v:n) {
            if(!v.isTextual() || v.textValue().isBlank() || v.textValue().codePointCount(0,v.textValue().length())>191) throw Fault.bad();
            // A well-formed but unresolvable opaque media reference conveys no access.
            try { id(v.textValue()); } catch(Fault badId) { throw Fault.missing(); }
            if(!result.add(v.textValue())) throw Fault.bad();
        }
        return List.copyOf(result);
    }
    record Product(String category,String name,BigDecimal price,String spec,boolean hasSpec,String description,
                   boolean hasDescription,List<String> images,Boolean enabled,Boolean recommended,Boolean feed,String version) {}
    static Product product(JsonNode body,boolean edit) {
        var keys=new ArrayList<>(List.of("product_category_id","product_name","sale_price","sku_spec_values","product_image_refs",
                "product_description","product_enabled","is_recommended","boarding_feed_enabled"));
        if(edit) keys.add("row_version");
        fields(body,keys.toArray(String[]::new));
        String spec="";
        if(body.hasNonNull("sku_spec_values")) {
            var n=body.get("sku_spec_values"); fields(n,"label"); spec=text(n,"label",128);
        }
        String description=null;
        if(body.hasNonNull("product_description")) {
            var n=body.get("product_description");
            if(!n.isTextual() || n.textValue().isEmpty() || n.textValue().codePointCount(0,n.textValue().length())>2000) throw Fault.bad();
            description=n.textValue();
        }
        return new Product(id(text(body,"product_category_id",20)),text(body,"product_name",128),money(body,"sale_price"),
                spec,body.has("sku_spec_values"),description,body.has("product_description"),refs(body,"product_image_refs"),
                flag(body,"product_enabled"),flag(body,"is_recommended"),flag(body,"boarding_feed_enabled"),
                edit?version(body,"row_version"):null);
    }
    static boolean bool(Object v) { return v instanceof Boolean b ? b : ((Number)v).intValue()!=0; }
    static String scope(String key,String store,Object... criteria) {
        return key+"/"+store+"/"+Arrays.toString(criteria);
    }
}
