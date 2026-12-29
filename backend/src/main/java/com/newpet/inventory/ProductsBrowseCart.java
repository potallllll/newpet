package com.newpet.inventory;

import static com.newpet.core.Data.*;
import static com.newpet.inventory.InventoryInput.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class ProductsBrowseCart {
    private final Data db;
    private final Writes writes;
    private final Pages pages;
    ProductsBrowseCart(Data db, Writes writes, Pages pages) {
        this.db=db; this.writes=writes; this.pages=pages;
    }

    // Deliberately select only displayable values, never load costs, counts or the entire private JSON.
    private static final String PUBLIC="""
SELECT CAST(p.product_id AS CHAR) product_id, CAST(p.sku_id AS CHAR) sku_id,
       CAST(p.product_category_id AS CHAR) product_category_id,p.product_name,p.spec_label,
       CAST(p.sale_price AS CHAR) sale_price,
       CASE WHEN p.available_inventory_qty>0 THEN 'available' ELSE 'out_of_stock' END inventory_status,
       p.product_detail->'$.product_image_refs' image_list,
       CASE WHEN JSON_TYPE(p.product_detail->'$.product_description')='STRING'
            THEN p.product_detail->>'$.product_description' END product_description,
       p.recommended_rank,p.boarding_feed_enabled
FROM product_sku p JOIN store s ON s.store_id=p.store_id AND s.store_status='active'
WHERE p.store_id=? AND p.product_enabled=TRUE
""";
    private void activeStore(String store) {
        db.one("SELECT 1 FROM store WHERE store_id=? AND store_status='active' FOR SHARE",store);
    }
    private Map<String,Object> project(String store,Map<String,Object> row) {
        String sku=row.get("sku_id").toString(),label=(String)row.get("spec_label");
        var visible=new ArrayList<String>();
        if(row.get("image_list")!=null) {
            var ids=db.decode(row.get("image_list"));
            if(ids.isArray()&&!ids.isEmpty()) {
                var eligible=new HashSet<String>();
                for(var a:db.rows("""
SELECT CAST(a.private_media_id AS CHAR) id FROM private_media_attachment a
JOIN private_media m ON m.private_media_id=a.private_media_id AND m.scope_kind=a.scope_kind AND m.scope_id=a.scope_id
WHERE a.scope_kind='store' AND a.scope_id=? AND a.resource_kind='product_sku' AND a.resource_id=?
 AND a.media_purpose='product_image' AND m.media_purpose='product_image' AND m.media_state='verified' AND a.detached_at IS NULL
""",store,sku)) eligible.add(a.get("id").toString());
                for(var ref:ids) if(ref.isTextual() && eligible.contains(ref.textValue())) visible.add(ref.textValue());
            }
        }
        // New internal query columns cannot become response fields by accident.
        return map("product_id",row.get("product_id"),"sku_id",sku,"product_category_id",row.get("product_category_id"),
                   "product_name",row.get("product_name"),"sku_spec_values",label.isEmpty()?null:map("label",label),
                   "sale_price",row.get("sale_price"),"inventory_status",row.get("inventory_status"),
                   "product_image_refs",visible,"product_description",row.get("product_description"),
                   "is_recommended",row.get("recommended_rank")!=null,"boarding_feed_enabled",bool(row.get("boarding_feed_enabled")));
    }
    public Map<String,Object> publicProduct(String store,String product) {
        // public details use product_id, never the SKU's independent identity.
        return project(store,db.one(PUBLIC+" AND p.product_id=CAST(? AS UNSIGNED)",store,product));
    }
    public Map<String,Object> list(String store,String category,String q,Boolean recommended,String cursor,int limit,String audience) {
        activeStore(store);
        String scope="public-products/"+db.encode(Arrays.asList(audience,store,category,q,recommended));
        var args=new ArrayList<Object>(); args.add(store);
        String sql=PUBLIC;
        if(category!=null) {
            db.one("SELECT 1 FROM product_category WHERE store_id=? AND product_category_id=?",store,category);
            sql+=" AND p.product_category_id=?"; args.add(category);
        }
        if(q!=null) { sql+=" AND LOCATE(?,p.product_name)>0"; args.add(q); }
        if(recommended!=null) sql+=recommended?" AND p.recommended_rank IS NOT NULL":" AND p.recommended_rank IS NULL";
        if(cursor!=null) {
            var keys=pages.verifiedPosition(cursor,scope).split(":",-1);
            if(keys.length!=3 || !Set.of("0","1").contains(keys[0])) throw Fault.bad();
            int rank;
            try { rank=Integer.parseInt(keys[1]); } catch(NumberFormatException ex) { throw Fault.bad(); }
            sql+=" AND ((p.recommended_rank IS NULL),COALESCE(p.recommended_rank,0),p.sku_id)>(?,?,CAST(? AS UNSIGNED))";
            args.add(Integer.valueOf(keys[0]));args.add(rank);args.add(id(keys[2]));
        }
        args.add(limit+1);
        var rows=db.rows(sql+" ORDER BY (p.recommended_rank IS NULL),COALESCE(p.recommended_rank,0),p.sku_id LIMIT ?",args.toArray());
        String next=null;
        if(rows.size()>limit) {
            rows=rows.subList(0,limit);
            var last=rows.getLast();var rank=last.get("recommended_rank");
            next=pages.cursor((rank==null?"1:0:":"0:"+rank+":")+last.get("sku_id"),scope);
        }
        return map("items",rows.stream().map(r->project(store,r)).toList(),"next_cursor",next);
    }

    private static final String CART="""
SELECT CAST(cart_id AS CHAR) cart_id,CAST(row_version AS CHAR) row_version,cart_note
FROM shopping_cart WHERE store_id=? AND customer_id=?
""";
    private static Map<String,Object> empty() {
        return map("cart_id",null,"row_version",null,"items",List.of(),"cart_note",null);
    }
    private String resolveCustomer(Actor a,String store,boolean write) {
        activeStore(store);
        var matches=db.rows("SELECT CAST(customer_id AS CHAR) id FROM store_customer WHERE store_id=? AND platform_user_id=? AND binding_state='bound'"
                        +(write?" FOR UPDATE":" FOR SHARE"),store,a.user());
        if(!matches.isEmpty()) return matches.getFirst().get("id").toString();

        // First access: a verified phone does not entitle a user to an unbound/other customer's records.
        // The write entry takes Sessions.Lock.USER before this lookup, serializing concurrent first use.
        var person=db.one("SELECT verified_mobile FROM platform_user WHERE platform_user_id=?",a.user());
        String mobile=(String)person.get("verified_mobile");
        if(mobile==null && !a.selfReported() || mobile!=null && mobile.isBlank()) throw new Fault(401,"AUTH_REQUIRED");
        String national=mobile!=null && mobile.startsWith("+86")?mobile.substring(3):mobile;
        if(mobile!=null && !db.rows("SELECT customer_id FROM store_customer WHERE store_id=? AND customer_contact_mobile IN (?,?)"
                     +(write?" FOR UPDATE":" FOR SHARE"),store,mobile,national).isEmpty())
            throw new Fault(409,"CUSTOMER_LINK_REQUIRED");
        if(!write) return null;
        db.write("""
INSERT INTO store_customer(store_id,platform_user_id,customer_name,customer_contact_mobile,binding_state,created_at)
VALUES(?,?,?,?,'bound',UTC_TIMESTAMP(3))
""",store,a.user(),mobile==null?"微信顾客":"顾客"+mobile.substring(Math.max(0,mobile.length()-4)),mobile);
        return db.lastId();
    }

    /** Must run inside the write transaction after Sessions.require(..., Lock.USER), before receipt lookup. */
    public String customerForWrite(Actor a,String store) { return resolveCustomer(a,store,true); }

    private Map<String,Object> populate(String store,Map<String,Object> head,boolean write) {
        head.put("items",db.rows("""
SELECT CAST(cart_item_id AS CHAR) cart_item_id, CAST(sku_id AS CHAR) sku_id, cart_quantity
FROM shopping_cart_item WHERE store_id=? AND cart_id=? ORDER BY shopping_cart_item.sku_id
"""+(write?" FOR UPDATE":""),store,head.get("cart_id")));
        return head;
    }
    public Map<String,Object> cart(Actor a,String store) {
        String customer=resolveCustomer(a,store,false);
        if(customer==null)return empty();
        var headers=db.rows(CART+" FOR SHARE",store,customer);
        return headers.isEmpty()?empty():populate(store,headers.getFirst(),false);
    }
    /** Resolve only the current customer's cart, and only inside a new submission, never before a retry lookup. */
    public Map<String,Object> lockForSubmit(String store,String customer,String cartId,String expectedVersion) {
        var head=db.one(CART+" AND cart_id=? FOR UPDATE",store,customer,cartId);
        versionMatches(expectedVersion,head.get("row_version"));
        var cart=populate(store,head,true);
        if(((List<?>)cart.get("items")).isEmpty()) throw new Fault(409,"STATE_CONFLICT");
        return cart;
    }
    /** Call only after lockForSubmit, in the transaction that already created the order and receipt. */
    public void clearSubmitted(String store,String customer,String cartId) {
        db.write("DELETE FROM shopping_cart_item WHERE store_id=? AND cart_id=?",store,cartId);
        db.write("UPDATE shopping_cart SET cart_note=NULL,row_version=row_version+1 WHERE store_id=? AND customer_id=? AND cart_id=?",
                 store,customer,cartId);
    }
    public Map<String,Object> replace(Actor actor,String store,JsonNode body,String key,String rid) {
        fields(body,"items","row_version","cart_note");
        String expected=body.has("row_version")?version(body,"row_version"):null;
        var items=body.path("items");
        if(!items.isArray()||items.size()>100)throw Fault.bad();
        var desired=new TreeMap<String,Integer>(IDS);
        for(var line:items) {
            fields(line,"sku_id","cart_quantity"); String sku=id(text(line,"sku_id",20));
            if(desired.putIfAbsent(sku,integer(line,"cart_quantity",1))!=null) throw Fault.bad();
        }
        String note=null;
        if(body.has("cart_note")) {
            var n=body.get("cart_note");
            if(!n.isTextual()||n.textValue().isEmpty()||n.textValue().codePointCount(0,n.textValue().length())>500)
                throw Fault.bad();
            note=n.textValue();
        }
        final String newNote=note, customer=customerForWrite(actor,store);
        var before=new LinkedHashMap<String,Object>();
        return writes.recorded(actor,store,"cart.replace",customer,key,body,rid,null,"shopping_cart",before,
            result->result.get("cart_id").toString(),()->before,()->{
                var headers=db.rows(CART+" FOR UPDATE",store,customer);
                boolean creating=headers.isEmpty();
                if(creating) {
                    if(expected!=null) throw new Fault(409,"VERSION_CONFLICT");
                    before.putAll(empty());
                } else {
                    var header=headers.getFirst();
                    if(expected!=null)versionMatches(expected,header.get("row_version"));
                    before.putAll(populate(store,header,true));
                }
                // Validate even a NOOP. Do not reserve here: quantities are customer requests, not inventory facts.
                for(String sku:desired.keySet())
                    db.one("SELECT sku_id FROM product_sku WHERE store_id=? AND sku_id=? AND product_enabled=TRUE FOR SHARE",store,sku);
                String cart;
                if(creating) {
                    db.write("INSERT INTO shopping_cart(store_id,customer_id,cart_note) VALUES(?,?,?)",store,customer,newNote);
                    cart=db.lastId();
                } else cart=before.get("cart_id").toString();
                var old=new TreeMap<String,Integer>(IDS);
                for(Object element:(List<?>)before.get("items")) {
                    var line=(Map<?,?>)element;
                    old.put(line.get("sku_id").toString(),((Number)line.get("cart_quantity")).intValue());
                }
                if(!creating && old.equals(desired) && Objects.equals(before.get("cart_note"),newNote)) return before;
                for(String sku:old.keySet()) if(!desired.containsKey(sku))
                    db.write("DELETE FROM shopping_cart_item WHERE store_id=? AND cart_id=? AND sku_id=?",store,cart,sku);
                for(var e:desired.entrySet()) {
                    String sku=e.getKey();int qty=e.getValue();
                    if(!old.containsKey(sku))
                        db.write("INSERT INTO shopping_cart_item(store_id,cart_id,sku_id,cart_quantity) VALUES(?,?,?,?)",store,cart,sku,qty);
                    else if(old.get(sku)!=qty)
                        db.write("UPDATE shopping_cart_item SET cart_quantity=? WHERE store_id=? AND cart_id=? AND sku_id=?",qty,store,cart,sku);
                }
                if(!creating) db.write("UPDATE shopping_cart SET cart_note=?,row_version=row_version+1 WHERE store_id=? AND customer_id=? AND cart_id=?",
                        newNote,store,customer,cart);
                return populate(store,db.one(CART,store,customer),false);
            },r->{});
    }
}
