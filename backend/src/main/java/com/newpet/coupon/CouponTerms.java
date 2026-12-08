package com.newpet.coupon;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.util.*;
import java.util.regex.Pattern;

/** The template storage envelope is private; only allowlisted fields may enter issued entitlements. */
final class CouponTerms {
    private CouponTerms() {}
    static final Comparator<String> IDS = Comparator.comparingInt(String::length).thenComparing(Comparator.naturalOrder());
    private static final Pattern RATE = Pattern.compile("0\\.(?=[0-9]{0,3}[1-9])[0-9]{1,4}");
    private static final Set<String> CATEGORIES = Set.of("wash","groom","other","boarding","product");
    private static final String[] KEYS = {"coupon_type","discount_amount","discount_rate","minimum_spend",
            "max_discount_amount","applicable_scope","validity_days"};

    static int positiveInt(JsonNode node) {
        if(!node.isIntegralNumber() || !node.canConvertToInt() || node.intValue()<1) throw Fault.bad();
        return node.intValue();
    }
    static List<String> ids(JsonNode array,int min) {
        if(!array.isArray() || array.size()<min || array.size()>100) throw Fault.bad();
        var unique=new LinkedHashSet<String>();
        for(var n:array) if(!n.isTextual() || !unique.add(id(n.textValue()))) throw Fault.bad();
        return List.copyOf(unique);
    }
    static void check(JsonNode terms) {
        fields(terms,KEYS);
        String kind=text(terms,"coupon_type",32);
        switch(kind){
            case "full_reduction","direct_discount" -> {
                positiveMoney(terms,"discount_amount");
                if(terms.has("discount_rate")||terms.has("max_discount_amount"))throw Fault.bad();
                if(kind.equals("full_reduction"))positiveMoney(terms,"minimum_spend");
                else if(terms.has("minimum_spend"))money(terms,"minimum_spend");
            }
            case "percentage_discount" -> {
                if(terms.has("discount_amount") || !RATE.matcher(text(terms,"discount_rate",6)).matches())throw Fault.bad();
                if(terms.has("minimum_spend"))money(terms,"minimum_spend");
                if(terms.has("max_discount_amount"))positiveMoney(terms,"max_discount_amount");
            }
            default -> throw Fault.bad();
        }
        positiveInt(terms.path("validity_days"));
        var scope=terms.path("applicable_scope");
        fields(scope,"business_types","service_item_ids","sku_ids");
        var types=scope.path("business_types"); var seen=new HashSet<String>();
        if(!types.isArray()||types.isEmpty()||types.size()>6)throw Fault.bad();
        for(var type:types)
            if(!type.isTextual()||!CATEGORIES.contains(type.textValue())||!seen.add(type.textValue()))throw Fault.bad();
        if(scope.has("service_item_ids"))ids(scope.path("service_item_ids"),0);
        if(scope.has("sku_ids"))ids(scope.path("sku_ids"),0);
    }
    static void checkReferences(Data db,String store,JsonNode terms){
        var scope=terms.path("applicable_scope");
        if(scope.has("service_item_ids")) ids(scope.get("service_item_ids"),0).stream().sorted(IDS).forEach(
                item->db.one("SELECT service_item_id FROM service_item WHERE store_id=? AND service_item_id=? FOR SHARE",store,item));
        if(scope.has("sku_ids")) ids(scope.get("sku_ids"),0).stream().sorted(IDS).forEach(
                sku->db.one("SELECT sku_id FROM product_sku WHERE store_id=? AND sku_id=? FOR SHARE",store,sku));
    }
    static String note(JsonNode body){
        if(!body.hasNonNull("coupon_note"))return null;
        var n=body.get("coupon_note");
        if(!n.isTextual() || n.textValue().codePointCount(0,n.textValue().length())>500)throw Fault.bad();
        return n.textValue();
    }

    /** Older templates may contain bare public terms. Never expose unknown/private JSON properties. */
    static JsonNode publicTerms(JsonNode raw){
        if(raw==null||!raw.isObject())throw Fault.unavailable();
        var source=raw.has("terms")?raw.get("terms"):raw;
        if(!source.isObject() || !source.path("applicable_scope").isObject()
                ||!source.path("coupon_type").isTextual() || !source.path("validity_days").isIntegralNumber())throw Fault.unavailable();
        ObjectNode out=((ObjectNode)source).deepCopy().retain(KEYS);
        ((ObjectNode)out.get("applicable_scope")).retain("business_types","service_item_ids","sku_ids");
        return out;
    }
    static boolean enabled(Object value){return value instanceof Boolean b?b:((Number)value).intValue()!=0;}
    static Map<String,Object> template(Data db,Map<String,Object> row){
        var raw=db.decode(row.get("terms_json"));
        return map("row_version",row.get("row_version"),"coupon_template_id",row.get("coupon_template_id"),
                "coupon_name",row.get("coupon_name"),"coupon_enabled",enabled(row.get("coupon_enabled")),
                "terms",publicTerms(raw),"coupon_note",raw.hasNonNull("coupon_note")?raw.get("coupon_note").textValue():null);
    }
    static final String SELECT = """
SELECT CAST(coupon_template_id AS CHAR) coupon_template_id,CAST(row_version AS CHAR) row_version,
       coupon_name,coupon_enabled,terms_json FROM coupon_template WHERE store_id=?
""";
}
