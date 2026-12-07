package com.newpet.inventory;

import static com.newpet.core.Data.*;
import static com.newpet.inventory.InventoryInput.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class StockIntakes {
    private final Data db;
    private final Pages pages;
    private final Writes writes;
    private final ProductCatalog catalog;
    private final ResourceMedia media;
    StockIntakes(Data db,Pages pages,Writes writes,ProductCatalog catalog,ResourceMedia media) {
        this.db=db; this.pages=pages; this.writes=writes; this.catalog=catalog; this.media=media;
    }
    private static final String HEAD="""
SELECT CAST(stock_intake_id AS CHAR) stock_intake_id, CAST(stock_intake_row_version AS CHAR) stock_intake_row_version,
       intake_status stock_intake_status,stock_intake_method,stock_intake_posted_at
FROM stock_intake WHERE store_id=?
""";
    private static final ZoneId SHANGHAI=ZoneId.of("Asia/Shanghai");
    private List<String> duplicates(String store,String intake) {
        return db.rows("""
SELECT DISTINCT CAST(h.stock_intake_id AS CHAR) id FROM stock_intake_document d
JOIN stock_intake_document prev ON prev.store_id=d.store_id AND prev.image_fingerprint=d.image_fingerprint
JOIN stock_intake h ON h.store_id=prev.store_id AND h.stock_intake_id=prev.stock_intake_id
WHERE d.store_id=? AND d.stock_intake_id=? AND h.stock_intake_id<>d.stock_intake_id AND h.intake_status='posted'
ORDER BY id
""",store,intake).stream().map(r->r.get("id").toString()).toList();
    }
    private Map<String,Object> fill(String store,Map<String,Object> row) {
        String id=row.get("stock_intake_id").toString();
        var items=new ArrayList<Map<String,Object>>();
        if("posted".equals(row.get("stock_intake_status"))) {
            for(var line:db.rows("""
SELECT CAST(sku_id AS CHAR) sku_id,stock_intake_quantity,CAST(purchase_unit_price AS CHAR) purchase_unit_price
FROM stock_intake_item WHERE store_id=? AND stock_intake_id=? ORDER BY stock_intake_item_id
""",store,id)) {
                if(line.get("purchase_unit_price")==null) line.remove("purchase_unit_price");
                items.add(line);
            }
        }
        row.put("items",items);row.put("recognized_items",List.of());
        row.put("duplicate_intake_ids",duplicates(store,id));return row;
    }
    public Map<String,Object> detail(String store,String intake) {
        return fill(store,db.one(HEAD+" AND stock_intake_id=?",store,intake));
    }
    public Map<String,Object> history(String store,String cursor,int limit) {
        LocalDate today=db.now().atZone(SHANGHAI).toLocalDate();
        String scope="intake-history/"+store+"/"+today;
        var args=new ArrayList<Object>(); args.add(store); args.add(utc(today.minusDays(14).atStartOfDay(SHANGHAI).toInstant()));
        args.add(utc(today.plusDays(1).atStartOfDay(SHANGHAI).toInstant()));
        String sql=HEAD+" AND intake_status='posted' AND stock_intake_posted_at>=? AND stock_intake_posted_at<?";
        if(cursor!=null) {
            var parts=pages.verifiedPosition(cursor,scope).split("~",-1);
            if(parts.length!=2) throw Fault.bad();
            sql+=" AND (stock_intake_posted_at,stock_intake_id)<(?,CAST(? AS UNSIGNED))";
            args.add(utc(instant(parts[0])));args.add(id(parts[1]));
        }
        args.add(limit+1);
        var rows=db.rows(sql+" ORDER BY stock_intake_posted_at DESC,stock_intake.stock_intake_id DESC LIMIT ?",args.toArray());
        String next=null;
        if(rows.size()>limit) {
            rows=rows.subList(0,limit);var last=rows.getLast();
            next=pages.cursor(last.get("stock_intake_posted_at")+"~"+last.get("stock_intake_id"),scope);
        }
        for(var row:rows) fill(store,row);
        return map("items",rows,"next_cursor",next);
    }
    public Map<String,Object> start(Actor a,JsonNode input,String key,String rid) {
        fields(input,"stock_intake_method","purchase_document_image_refs");
        String method=text(input,"stock_intake_method",16);
        var photos=refs(input,"purchase_document_image_refs");
        if("ai_photo".equals(method)) throw Fault.unavailable();
        if(!"manual".equals(method)) throw Fault.bad();
        String store=a.store();
        return writes.recorded(a,store,"stock_intake.start",null,key,input,rid,null,"stock_intake",null,
                r->r.get("stock_intake_id").toString(),()->{
            db.write("""
INSERT INTO stock_intake(store_id,stock_intake_method,intake_status,created_at)
VALUES(?,'manual','editing',UTC_TIMESTAMP(3))
""",store);
            String intake=db.lastId();
            if(photos!=null && !photos.isEmpty()) {
                media.replace(store,"stock_intake",intake,"intake_document",photos);
                int slot=0;
                for(String ref:photos) {
                    var asset=db.one("""
SELECT verified_sha256 FROM private_media WHERE scope_kind='store' AND scope_id=? AND private_media_id=?
 AND media_purpose='intake_document' AND media_state='verified' FOR UPDATE
""",store,ref);
                    db.write("""
INSERT INTO stock_intake_document(store_id,stock_intake_id,document_slot,media_ref,image_fingerprint)
VALUES(?,?,?,?,?)
""",store,intake,++slot,ref,asset.get("verified_sha256"));
                }
            }
            return detail(store,intake);
        },r->{});
    }
    private record Line(JsonNode original,String id,Product product,int qty,BigDecimal price) {}
    private List<Line> lines(JsonNode input) {
        var items=input.get("items");
        if(items==null||!items.isArray()||items.isEmpty()||items.size()>200) throw Fault.bad();
        var lines=new ArrayList<Line>();
        for(var line:items) {
            boolean fresh=line.has("new_product");
            fields(line,fresh?"new_product":"sku_id","stock_intake_quantity","purchase_unit_price");
            lines.add(new Line(line,fresh?null:id(text(line,"sku_id",20)),
                    fresh?product(line.get("new_product"),false):null,integer(line,"stock_intake_quantity",1),
                    line.has("purchase_unit_price")?money(line,"purchase_unit_price"):null));
        }
        return lines;
    }
    public Map<String,Object> post(Actor a,String intake,JsonNode input,String key,String rid) {
        fields(input,"stock_intake_row_version","items","duplicate_warning_acknowledged");
        String store=a.store(),expected=version(input,"stock_intake_row_version");
        var lines=lines(input);var ack=flag(input,"duplicate_warning_acknowledged");
        var before=new LinkedHashMap<String,Object>();
        return writes.recorded(a,store,"stock_intake.post",intake,key,input,rid,null,"stock_intake",before,r->intake,()->{
            var head=db.one(HEAD+" AND stock_intake_id=? FOR UPDATE",store,intake);
            if(!"editing".equals(head.get("stock_intake_status"))) throw state();
            if(!"manual".equals(head.get("stock_intake_method"))) throw Fault.unavailable();
            versionMatches(expected,head.get("stock_intake_row_version"));
            before.putAll(fill(store,head));
            // Serialize confirmation for different uploads of the same verified photo.
            for(var hash:db.rows("""
SELECT DISTINCT HEX(image_fingerprint) fingerprint FROM stock_intake_document
WHERE store_id=? AND stock_intake_id=? ORDER BY fingerprint
""",store,intake)) db.rows("""
SELECT stock_intake_id FROM stock_intake_document FORCE INDEX(ix_intake_fingerprint) WHERE store_id=? AND image_fingerprint=UNHEX(?)
ORDER BY stock_intake_id,document_slot FOR UPDATE
""",store,hash.get("fingerprint"));
            if(!Boolean.TRUE.equals(ack)&&!duplicates(store,intake).isEmpty()) throw new Fault(422,"CHECK_REQUIRED");
            var categories=new TreeSet<String>(IDS);var existing=new TreeSet<String>(IDS);
            for(var line:lines) {
                if(line.product()!=null)categories.add(line.product().category());else existing.add(line.id());
            }
            for(String cat:categories) catalog.lockCategory(store,cat);
            var counts=new TreeMap<String,Integer>(IDS);var reserved=new HashMap<String,Integer>();
            for(String sku:existing) {
                var current=db.one("""
SELECT on_hand_inventory_qty,reserved_inventory_qty FROM product_sku WHERE store_id=? AND sku_id=? FOR UPDATE
""",store,sku);
                counts.put(sku,((Number)current.get("on_hand_inventory_qty")).intValue());
                reserved.put(sku,((Number)current.get("reserved_inventory_qty")).intValue());
            }
            var postedAt=utc(db.now());
            int index=0;
            for(var line:lines) {
                String sku=line.id();
                if(line.product()!=null) {
                    sku=catalog.insert(store,line.product()); counts.put(sku,0); reserved.put(sku,0);
                    db.write("""
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,new_state,related_request_id,audit_created_at)
VALUES(?,?,?,'product.create_from_intake','product_sku',?,?,?,UTC_TIMESTAMP(3))
""",store,"merchant_owner".equals(a.role())?"owner":"staff",a.staff(),sku,
                            db.encode(map("stock_intake_id",intake,"new_product",line.original().get("new_product"))),rid);
                }
                int prior=counts.get(sku);
                long after=(long)prior+line.qty();
                if(after>Integer.MAX_VALUE) throw new Fault(422,"BUSINESS_RULE_VIOLATION");
                db.write("""
INSERT INTO stock_intake_item(store_id,stock_intake_id,sku_id,item_input,stock_intake_quantity,purchase_unit_price)
VALUES(?,?,?,?,?,?)
""",store,intake,sku,db.encode(line.original()),line.qty(),line.price());
                db.write("""
INSERT INTO inventory_movement(store_id,sku_id,fact_type,fact_id,fact_sequence,on_hand_before,reserved_before,
       on_hand_delta,reserved_delta,occurred_at,recorded_at)
VALUES(?,?,'intake',?,?,?,?,?,0,?,?)
""",store,sku,intake,++index,prior,reserved.get(sku),line.qty(),postedAt,postedAt);
                counts.put(sku,(int)after);
            }
            for(var entry:counts.entrySet()) db.write("""
UPDATE product_sku SET on_hand_inventory_qty=?,row_version=row_version+1 WHERE store_id=? AND sku_id=?
""",entry.getValue(),store,entry.getKey());
            db.write("""
UPDATE stock_intake SET intake_status='posted',stock_intake_confirmed_by_staff_id=?,stock_intake_posted_at=?,
      stock_intake_row_version=stock_intake_row_version+1 WHERE store_id=? AND stock_intake_id=?
""",a.staff(),postedAt,store,intake);
            return detail(store,intake);
        },r->{});
    }
}
