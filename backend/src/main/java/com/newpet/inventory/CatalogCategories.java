package com.newpet.inventory;

import static com.newpet.core.Data.*;
import static com.newpet.inventory.InventoryInput.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import java.util.*;

class CatalogCategories {
    final Data db;
    final Pages pages;
    final Writes writes;
    CatalogCategories(Data db,Pages pages,Writes writes) { this.db=db; this.pages=pages; this.writes=writes; }

    private static final String CATEGORY = """
SELECT CAST(product_category_id AS CHAR) product_category_id, product_category_name,
       product_category_sort_order, product_category_is_fallback
FROM product_category WHERE store_id=?
""";
    Map<String,Object> lockCategory(String store,String category) {
        var row=db.one(CATEGORY+" AND product_category_id=? FOR UPDATE",store,category);
        row.put("product_category_is_fallback",bool(row.get("product_category_is_fallback")));
        return row;
    }
    public Map<String,Object> categories(String store,String cursor,int limit) {
        String scope="categories/"+store;
        var args=new ArrayList<Object>(); args.add(store);
        String sql=CATEGORY;
        if(cursor!=null) {
            var parts=pages.verifiedPosition(cursor,scope).split(":",-1);
            if(parts.length!=2) throw Fault.bad();
            try { args.add(Integer.parseInt(parts[0])); } catch(NumberFormatException e) {throw Fault.bad();}
            args.add(id(parts[1]));
            sql+=" AND (product_category_sort_order,product_category_id)>(?,CAST(? AS UNSIGNED))";
        }
        args.add(limit+1);
        var rows=db.rows(sql+" ORDER BY product_category_sort_order,product_category.product_category_id LIMIT ?",args.toArray());
        for(var row:rows) row.put("product_category_is_fallback",bool(row.get("product_category_is_fallback")));
        String next=null;
        if(rows.size()>limit) {
            rows=rows.subList(0,limit);
            var last=rows.getLast();
            next=pages.cursor(last.get("product_category_sort_order")+":"+last.get("product_category_id"),scope);
        }
        return map("items",rows,"next_cursor",next);
    }
    public Map<String,Object> saveCategory(Actor a,String category,JsonNode input,String key,String rid) {
        fields(input,"product_category_name","product_category_sort_order");
        String name=text(input,"product_category_name",64), store=a.store();
        int sort=integer(input,"product_category_sort_order",Integer.MIN_VALUE);
        boolean create=category==null;
        var before=new LinkedHashMap<String,Object>();
        return writes.recorded(a,store,create?"category.create":"category.edit",category,key,input,rid,null,
                "product_category",create?null:before,r->r.get("product_category_id").toString(),create?null:()->before,()->{
            String cid=category;
            if(create) {
                db.write("""
INSERT INTO product_category(store_id,product_category_name,product_category_sort_order,product_category_is_fallback)
VALUES(?,?,?,FALSE)
""",store,name,sort); cid=db.lastId();
            } else {
                before.putAll(lockCategory(store,cid));
                if(bool(before.get("product_category_is_fallback"))) throw state();
                if(name.equals(before.get("product_category_name")) && sort==((Number)before.get("product_category_sort_order")).intValue())
                    return before;
                db.write("UPDATE product_category SET product_category_name=?,product_category_sort_order=? WHERE store_id=? AND product_category_id=?",
                        name,sort,store,cid);
            }
            return lockCategory(store,cid);
        },r->{});
    }
    public void removeCategory(Actor a,String category,String key,String rid) {
        var before=new LinkedHashMap<String,Object>();
        String store=a.store();
        writes.recorded(a,store,"category.remove",category,key,Map.of(),rid,null,"product_category",before,r->category,()->{
            // Prove the requested tenant resource first, including on stores requiring a backfill.
            db.one(CATEGORY+" AND product_category_id=?",store,category);
            var fallback=db.rows("SELECT CAST(product_category_id AS CHAR) id FROM product_category WHERE store_id=? AND product_category_is_fallback",store);
            if(fallback.isEmpty()) throw Fault.unavailable();
            String target=fallback.getFirst().get("id").toString();
            if(category.equals(target)) throw state();
            var locks=new TreeSet<String>(IDS); locks.add(target);locks.add(category);
            for(String c:locks) {
                var row=lockCategory(store,c);
                if(category.equals(c)) before.putAll(row);
                else if(!bool(row.get("product_category_is_fallback"))) throw state();
            }
            var moved=db.rows("""
SELECT CAST(sku_id AS CHAR) id FROM product_sku WHERE store_id=? AND product_category_id=?
ORDER BY product_sku.sku_id FOR UPDATE
""",store,category);
            for(var row:moved) {
                String sku=row.get("id").toString();
                db.write("""
UPDATE product_sku SET product_category_id=?,row_version=row_version+1 WHERE store_id=? AND sku_id=? AND product_category_id=?
""",target,store,sku,category);
                db.write("""
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,related_request_id,audit_created_at)
VALUES(?,?,?,'product.category_move','product_sku',?, ?,?,?,UTC_TIMESTAMP(3))
""",store,"merchant_owner".equals(a.role())?"owner":"staff",a.staff(),sku,
                        db.encode(map("product_category_id",category)),db.encode(map("product_category_id",target)),rid);
            }
            db.write("DELETE FROM product_category WHERE store_id=? AND product_category_id=?",store,category);
            return map("deleted",true,"moved_count",moved.size(),"moved_to_category_id",target);
        },r->{});
    }
}
