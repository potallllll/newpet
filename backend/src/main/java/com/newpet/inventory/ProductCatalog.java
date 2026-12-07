package com.newpet.inventory;

import static com.newpet.core.Data.*;
import static com.newpet.inventory.InventoryInput.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import java.math.BigDecimal;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class ProductCatalog extends CatalogCategories {
    private final ResourceMedia media;
    ProductCatalog(Data db, Pages pages, Writes writes, ResourceMedia media) {
        super(db,pages,writes); this.media=media;
    }
    private static final String CREATED="COALESCE(p.product_detail->>'$.created_at','')";
    private static final String SKU="""
SELECT CAST(p.sku_id AS CHAR) sku_id,CAST(p.product_id AS CHAR) product_id,
       CAST(p.product_category_id AS CHAR) product_category_id,p.product_name,p.spec_label,
       CAST(p.sale_price AS CHAR) sale_price,p.on_hand_inventory_qty,p.reserved_inventory_qty,
       p.available_inventory_qty,p.product_enabled,p.boarding_feed_enabled,p.recommended_rank,
       p.product_detail,CAST(p.row_version AS CHAR) row_version,
       COALESCE(p.product_detail->>'$.created_at','') created_key
FROM product_sku p WHERE p.store_id=?
""";
    private Map<String,Object> view(String store,Map<String,Object> raw) {
        var detail=db.decode(raw.remove("product_detail"));raw.remove("created_key");
        String label=(String)raw.remove("spec_label");
        raw.put("sku_spec_values",label.isEmpty()?null:map("label",label));
        raw.put("product_description",detail.hasNonNull("product_description")?detail.path("product_description").textValue():null);
        raw.put("is_recommended",raw.remove("recommended_rank")!=null);
        for(String field:List.of("product_enabled","boarding_feed_enabled")) raw.put(field,bool(raw.get(field)));
        raw.put("inventory_status",((Number)raw.get("available_inventory_qty")).intValue()>0?"available":"out_of_stock");
        var visible=new ArrayList<String>();
        if(detail.path("product_image_refs").isArray()&&!detail.path("product_image_refs").isEmpty()) {
            var allowed=new HashSet<String>();
            db.rows("""
SELECT CAST(a.private_media_id AS CHAR) id FROM private_media_attachment a
JOIN private_media m ON m.private_media_id=a.private_media_id AND m.scope_id=a.scope_id AND m.scope_kind=a.scope_kind
WHERE a.scope_kind='store' AND a.scope_id=? AND a.media_purpose='product_image' AND m.media_purpose='product_image'
 AND a.resource_kind='product_sku' AND a.resource_id=? AND a.detached_at IS NULL AND m.media_state='verified'
""",store,raw.get("sku_id")).forEach(row->allowed.add(row.get("id").toString()));
            for(var ref:detail.path("product_image_refs")) if(allowed.contains(ref.textValue())) visible.add(ref.textValue());
        }
        raw.put("product_image_refs",visible);return raw;
    }
    public Map<String,Object> products(String store,String q,Boolean enabled,String cursor,int limit) {
        var scope="products/"+db.encode(Arrays.asList(store,q,enabled));
        var args=new ArrayList<Object>();args.add(store);
        String sql=SKU;
        if(enabled!=null) { sql+=" AND p.product_enabled=?"; args.add(enabled); }
        if(q!=null) {
            sql+=" AND (LOCATE(?,p.product_name)>0 OR LOCATE(?,p.barcode)>0)";args.add(q);args.add(q);
        }
        if(cursor!=null) {
            var parts=pages.verifiedPosition(cursor,scope).split("~",-1);
            if(parts.length!=2) throw Fault.bad();
            sql+=" AND ("+CREATED+",p.sku_id)<(?,CAST(? AS UNSIGNED))";args.add(parts[0]);args.add(id(parts[1]));
        }
        args.add(limit+1);
        var rows=db.rows(sql+" ORDER BY "+CREATED+" DESC,p.sku_id DESC LIMIT ?",args.toArray());
        String next=null;
        if(rows.size()>limit) {
            rows=rows.subList(0,limit);var last=rows.getLast();
            next=pages.cursor(last.get("created_key")+"~"+last.get("sku_id"),scope);
        }
        for(var row:rows) view(store,row);
        return map("items",rows,"next_cursor",next);
    }
    /** Staff whitelist used for an inventory adjustment and its immutable receipt. */
    Map<String,Object> staffProduct(String store,String sku,boolean lock) {
        return view(store,raw(store,sku,lock));
    }
    private Map<String,Object> raw(String store,String sku,boolean lock) {
        return db.one(SKU+" AND p.sku_id=?"+(lock?" FOR UPDATE":""),store,sku);
    }
    /** Caller already owns an exclusive lock on the intended live category. */
    String insert(String store,Product p) {
        var images=p.images()==null?List.<String>of():p.images();
        db.write("""
INSERT INTO product_sku(store_id,product_id,product_category_id,product_name,spec_label,sale_price,
     product_enabled,boarding_feed_enabled,recommended_rank,product_detail)
VALUES(?,UUID_SHORT(),?,?,?,?,?,?,?,JSON_OBJECT('product_description',?, 'product_image_refs',CAST(? AS JSON),
        'created_at',CAST(UTC_TIMESTAMP(3) AS CHAR)))
""",store,p.category(),p.name(),p.spec(),p.price(),p.enabled()==null||p.enabled(),Boolean.TRUE.equals(p.feed()),
                Boolean.TRUE.equals(p.recommended())?1:null,p.description(),db.encode(images));
        String sku=db.lastId();
        if(!images.isEmpty()) media.replace(store,"product_sku",sku,"product_image",images);
        return sku;
    }
    public Map<String,Object> saveProduct(Actor a,String sku,JsonNode input,String key,String rid) {
        boolean create=sku==null; String store=a.store();var p=product(input,!create);
        var before=new LinkedHashMap<String,Object>();
        return writes.recorded(a,store,create?"product.create":"product.edit",sku,key,input,rid,null,"product_sku",
                create?null:before,r->r.get("sku_id").toString(),create?null:()->before,()->{
            lockCategory(store,p.category());
            if(create) return view(store,raw(store,insert(store,p),false));
            var row=raw(store,sku,true);
            JsonNode old=db.decode(row.get("product_detail"));
            String oldSpec=row.get("spec_label").toString();Object rank=row.get("recommended_rank");
            before.putAll(view(store,row));
            versionMatches(p.version(),before.get("row_version"));
            String label=p.hasSpec()?p.spec():oldSpec;
            String description=p.hasDescription()?p.description():(String)before.get("product_description");
            boolean enabled=p.enabled()!=null?p.enabled():bool(before.get("product_enabled"));
            boolean feed=p.feed()!=null?p.feed():bool(before.get("boarding_feed_enabled"));
            boolean rec=p.recommended()!=null?p.recommended():rank!=null;
            var originalImages=new ArrayList<String>();
            if(old.path("product_image_refs").isArray())
                for(var image:old.path("product_image_refs")) originalImages.add(image.textValue());
            var images=p.images()==null?originalImages:p.images();
            // An explicit selection must still be authorized when its IDs match the stored list.
            boolean sameImages=p.images()==null ||
                    (images.equals(originalImages) && images.equals(before.get("product_image_refs")));
            if(p.images()!=null) media.replace(store,"product_sku",sku,"product_image",images);
            if(p.category().equals(before.get("product_category_id")) && p.name().equals(before.get("product_name")) &&
                    p.price().compareTo(new BigDecimal(before.get("sale_price").toString()))==0 && label.equals(oldSpec) &&
                    Objects.equals(description,before.get("product_description")) && enabled==bool(before.get("product_enabled")) &&
                    feed==bool(before.get("boarding_feed_enabled")) && rec==(rank!=null) && sameImages)
                return before;
            Object nextRank=rec?(rank==null?Integer.valueOf(1):rank):null;
            db.write("""
UPDATE product_sku SET product_category_id=?,product_name=?,spec_label=?,sale_price=?,product_enabled=?,boarding_feed_enabled=?,
       recommended_rank=?,product_detail=JSON_SET(product_detail,'$.product_description',?,
       '$.product_image_refs',CAST(? AS JSON)),row_version=row_version+1 WHERE store_id=? AND sku_id=?
""",p.category(),p.name(),label,p.price(),enabled,feed,nextRank,description,db.encode(images),store,sku);
            return view(store,raw(store,sku,false));
        },r->{});
    }
    public void deleteProduct(Actor a,String sku,String expected,String key,String rid) {
        String store=a.store(); var before=new LinkedHashMap<String,Object>();
        writes.recorded(a,store,"product.delete",sku,key,map("row_version",expected),rid,null,"product_sku",before,r->sku,()->{
            var row=raw(store,sku,true);
            before.putAll(view(store,row));
            versionMatches(expected,before.get("row_version"));
            if(((Number)before.get("on_hand_inventory_qty")).intValue()!=0 || ((Number)before.get("reserved_inventory_qty")).intValue()!=0)
                throw state();
            for(String table:List.of("consumption_order_item","invite_code","shopping_cart_item","inventory_reservation",
                                     "stock_intake_item","product_return","inventory_movement"))
                if(!db.rows("SELECT 1 FROM "+table+" WHERE store_id=? AND sku_id=? LIMIT 1",store,sku).isEmpty()) throw state();
            media.replace(store,"product_sku",sku,"product_image",List.of());
            db.write("DELETE FROM product_sku WHERE store_id=? AND sku_id=?",store,sku);
            return map("deleted",true);
        },r->{});
    }
}
