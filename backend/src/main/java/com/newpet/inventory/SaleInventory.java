package com.newpet.inventory;

import static com.newpet.core.Data.*;
import static com.newpet.inventory.InventoryInput.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Component;

/** Each method runs inside the caller's one READ_COMMITTED write transaction.
 * Existing sales always lock the order and its settlement before calling lock(), then coupon locks last. */
@Component
public class SaleInventory {
    private final Data db;
    private final Writes writes;
    private final ProductCatalog catalog;
    SaleInventory(Data db, Writes writes, ProductCatalog catalog) {
        this.db=db; this.writes=writes; this.catalog=catalog;
    }

    public record Line(String id,String sku,int requested,Integer confirmed,BigDecimal unitPrice) {}
    private record Reservation(String sku,int qty,String status,Instant expiresAt,BigInteger version) {}

    /** Mutable private working balances support multiple different order items referencing the same SKU. */
    public static final class Locked {
        private final String store, order;
        private final List<Line> lines;
        private final Map<String,Line> items;
        private final Map<String,Reservation> reservations;
        private final Map<String,Map<String,Object>> skus;
        private Locked(String store,String order,List<Line> lines,Map<String,Reservation> reservations,
                       Map<String,Map<String,Object>> skus) {
            this.store=store; this.order=order; this.lines=List.copyOf(lines);
            this.reservations=reservations; this.skus=skus;
            this.items=new HashMap<>();
            for(Line line:lines) this.items.put(line.id(),line);
        }
        public List<Line> lines() { return lines; }
        public Map<String,Object> sku(String skuId) {
            Map<String,Object> row=skus.get(skuId);
            if(row==null) throw Fault.missing();
            return Collections.unmodifiableMap(row);
        }
        public Line item(String id) {
            Line row=items.get(id); if(row==null) throw Fault.missing(); return row;
        }
    }

    /** Individual primary-key reads guarantee physical X-lock acquisition order, not merely result ordering. */
    public Map<String,Map<String,Object>> lockSkus(String store,Collection<String> skuIds) {
        var ids=new TreeSet<String>(IDS);
        for(String sku:skuIds) ids.add(id(sku));
        var skus=new LinkedHashMap<String,Map<String,Object>>();
        for(String sku:ids) {
            var row=db.one("""
SELECT CAST(sku_id AS CHAR) sku_id,CAST(product_id AS CHAR) product_id,
       CAST(product_category_id AS CHAR) product_category_id,product_name,spec_label,sale_price,product_enabled,
       boarding_feed_enabled,on_hand_inventory_qty,reserved_inventory_qty,available_inventory_qty,CAST(row_version AS CHAR) row_version
FROM product_sku WHERE store_id=? AND sku_id=? FOR UPDATE
""",store,sku);
            row.put("product_enabled",bool(row.get("product_enabled")));
            Object feed = row.get("boarding_feed_enabled");
            row.put("boarding_feed_enabled",feed != null && bool(feed));
            skus.put(sku,row);
        }
        return skus;
    }

    public Locked lock(String store,String order) {
        var lines=new ArrayList<Line>();
        var skuIds=new TreeSet<String>(IDS);
        for(var row:db.rows("""
SELECT CAST(i.order_item_id AS CHAR) item,CAST(i.sku_id AS CHAR) sku,i.item_kind,i.requested_quantity,
       i.confirmed_quantity,i.item_original_unit_price
FROM consumption_order_item i WHERE i.store_id=? AND i.order_id=?
ORDER BY i.sku_id,i.order_item_id FOR UPDATE
""",store,order)) {
            if(!"product".equals(row.get("item_kind")) || row.get("sku")==null) throw state();
            String sku=(String)row.get("sku");
            skuIds.add(sku);
            Number confirmed=(Number)row.get("confirmed_quantity");
            lines.add(new Line((String)row.get("item"),sku,quantity(row.get("requested_quantity")),
                    confirmed==null?null:quantity(confirmed),(BigDecimal)row.get("item_original_unit_price")));
        }
        if(lines.isEmpty()) throw state();
        var holds=new HashMap<String,Reservation>();
        for(var row:db.rows("""
SELECT CAST(r.order_item_id AS CHAR) item,CAST(r.sku_id AS CHAR) sku,r.reserved_qty,r.reservation_status,
       r.expires_at,CAST(r.row_version AS CHAR) version
FROM inventory_reservation r WHERE r.store_id=? AND r.order_id=?
ORDER BY r.sku_id,r.order_item_id FOR UPDATE
""",store,order)) {
            holds.put((String)row.get("item"),new Reservation((String)row.get("sku"),quantity(row.get("reserved_qty")),
                    (String)row.get("reservation_status"),when(row.get("expires_at")),new BigInteger((String)row.get("version"))));
        }
        return new Locked(store,order,lines,holds,lockSkus(store,skuIds));
    }

    private static int quantity(Object value) {
        if(!(value instanceof Number n) || n.longValue()<0 || n.longValue()>Integer.MAX_VALUE) throw state();
        return n.intValue();
    }
    private static Instant when(Object value) {
        if(value==null) return null;
        if(value instanceof Instant i) return i;
        if(value instanceof LocalDateTime t) return t.toInstant(ZoneOffset.UTC);
        if(value instanceof java.sql.Timestamp t) return t.toLocalDateTime().toInstant(ZoneOffset.UTC);
        return instant(value.toString());
    }
    private static Fault unavailable() { return new Fault(422,"INVENTORY_UNAVAILABLE"); }
    private static BigInteger next(Object value) {
        BigInteger n=new BigInteger(value.toString()).add(BigInteger.ONE);
        if(n.bitLength()>64) throw state();
        return n;
    }

    /** Real ledger and balances move together. Generated available/after values are never overwritten. */
    private void movement(String store, Map<String,Object> sku, String type, String fact, Object sequence,
                          int stockDelta, int reservedDelta, Instant occurred) {
        int on=quantity(sku.get("on_hand_inventory_qty")), held=quantity(sku.get("reserved_inventory_qty"));
        long total=(long)on+stockDelta, reserved=(long)held+reservedDelta;
        if(total>Integer.MAX_VALUE||reserved<0||total<reserved) throw unavailable();
        String skuId=(String)sku.get("sku_id");
        db.write("""
INSERT INTO inventory_movement(store_id,sku_id,fact_type,fact_id,fact_sequence,on_hand_before,reserved_before,
     on_hand_delta,reserved_delta,occurred_at,recorded_at)
VALUES (?,?,?,?,?,?,?,?,?,COALESCE(?,UTC_TIMESTAMP(3)),UTC_TIMESTAMP(3))
""",store,skuId,type,fact,sequence.toString(),on,held,stockDelta,reservedDelta,occurred==null?null:utc(occurred));
        int changed=db.write("""
UPDATE product_sku SET on_hand_inventory_qty=?,reserved_inventory_qty=?,row_version=row_version+1
WHERE store_id=? AND sku_id=?
""",total,reserved,store,skuId);
        if(changed!=1) throw state();
        sku.put("on_hand_inventory_qty",(int)total);
        sku.put("reserved_inventory_qty",(int)reserved);
        sku.put("available_inventory_qty",(int)(total-reserved));
        sku.put("row_version",next(sku.get("row_version")).toString());
    }

    private static void validInput(Locked ctx,Map<String,Integer> desired) {
        for(var e:desired.entrySet()) {
            ctx.item(e.getKey()); // Same result for unknown and out-of-order identifiers.
            if(e.getValue()==null || e.getValue()<0) throw Fault.bad();
        }
    }
    /** A requested order may have edited display quantities but must not possess stock reservations yet. */
    public void requireUnreserved(Locked ctx) {
        if(!ctx.reservations.isEmpty()) throw state();
    }
    public void reserve(Locked ctx,Map<String,Integer> desired,Instant expiresAt) {
        validInput(ctx,desired);
        requireUnreserved(ctx);
        if(desired.size()!=ctx.lines.size()) throw Fault.bad();
        for(Line line:ctx.lines) {
            int target=desired.get(line.id());
            if(target>0) changeReservation(ctx,line,target,expiresAt);
        }
    }

    /** Verifies the whole immutable root/line/deadline relationship before settlement or expiry.
     * A removed line may retain a released row with its last positive quantity for history. */
    private void verifyHolds(Locked ctx,Instant deadline,boolean requirePositive,boolean checkDeadline) {
        var bySku=new HashMap<String,Long>();
        boolean hasHeld=false;
        for(Line line:ctx.lines) {
            Reservation r=ctx.reservations.get(line.id());
            int expected=line.confirmed()==null?0:line.confirmed();
            if(r!=null && !r.sku().equals(line.sku())) throw state();
            if(expected==0) {
                if(r!=null && !"released".equals(r.status())) throw state();
                continue;
            }
            if(r==null || !"held".equals(r.status()) || r.qty()!=expected
                    || (checkDeadline && !Objects.equals(r.expiresAt(),deadline))) throw state();
            hasHeld=true; bySku.merge(line.sku(),(long)expected,Long::sum);
        }
        if(requirePositive && !hasHeld) throw state();
        for(var e:bySku.entrySet()) {
            var sku=ctx.sku(e.getKey());int held=quantity(sku.get("reserved_inventory_qty")),on=quantity(sku.get("on_hand_inventory_qty"));
            if(e.getValue()>held || held>on) throw unavailable();
        }
    }
    public void requireDue(Locked ctx,Object orderHoldExpiresAt) {
        Instant deadline=when(orderHoldExpiresAt);
        if(deadline!=null && !db.now().isBefore(deadline)) throw state();
        verifyHolds(ctx,deadline,true,true);
    }
    public boolean expiredHeld(Locked ctx,Object orderHoldExpiresAt) {
        Instant deadline=when(orderHoldExpiresAt);
        if(deadline==null || db.now().isBefore(deadline)) return false;
        verifyHolds(ctx,deadline,true,true); return true;
    }
    public void resize(Locked ctx,Map<String,Integer> desired) {
        validInput(ctx,desired);
        var first=ctx.reservations.values().stream().filter(r->"held".equals(r.status())).findFirst().orElseThrow(InventoryInput::state);
        Instant deadline=first.expiresAt();
        requireDue(ctx,deadline);
        // Release before increasing another line of the same SKU; no false out-of-stock due to input order.
        for(boolean increasing:new boolean[]{false,true}) for(Line line:ctx.lines) {
            if(!desired.containsKey(line.id())) continue;
            int prior=line.confirmed()==null?0:line.confirmed(), target=desired.get(line.id());
            if(target!=prior && (target>prior)==increasing) changeReservation(ctx,line,target,deadline);
        }
    }
    private void changeReservation(Locked ctx,Line line,int target,Instant deadline) {
        var r=ctx.reservations.get(line.id());
        if(r!=null && (!r.sku().equals(line.sku()) || "sold".equals(r.status()))) throw state();
        int prior=r!=null && "held".equals(r.status())?r.qty():0;
        int delta=target-prior;
        if(delta==0) return;
        var sku=ctx.skus.get(line.sku());
        if(delta>0 && !bool(sku.get("product_enabled"))) throw unavailable();
        BigInteger seq=r==null?BigInteger.ONE:next(r.version());
        String status=target==0?"released":"held";
        movement(ctx.store,sku,delta>0?"reserve":"release",line.id(),seq,0,delta,null);
        int stored=target>0?target:prior; // V001 preserves a positive historical quantity on release.
        if(r==null) {
            db.write("""
INSERT INTO inventory_reservation(store_id,order_id,order_item_id,sku_id,reserved_qty,reservation_status,expires_at)
VALUES (?,?,?,?,?,'held',?)
""",ctx.store,ctx.order,line.id(),line.sku(),stored,deadline==null?null:utc(deadline));
        } else {
            if(!Objects.equals(r.expiresAt(),deadline)) throw state();
            if(db.write("""
UPDATE inventory_reservation SET reserved_qty=?,reservation_status=?,row_version=row_version+1
WHERE store_id=? AND order_id=? AND order_item_id=?
""",stored,status,ctx.store,ctx.order,line.id())!=1) throw state();
        }
        ctx.reservations.put(line.id(),new Reservation(line.sku(),stored,status,deadline,seq));
    }

    public void release(Locked ctx) {
        verifyHolds(ctx,null,false,false);
        for(Line line:ctx.lines) {
            var r=ctx.reservations.get(line.id());
            if(r!=null && "held".equals(r.status())) changeReservation(ctx,line,0,r.expiresAt());
        }
    }
    /** A waiver may not bypass a delisted SKU (03e §13); a prior hold remains releasable. */
    public void requireSellable(Locked ctx) {
        for(Line line:ctx.lines) {
            var hold=ctx.reservations.get(line.id());
            if(hold!=null && "held".equals(hold.status()) && !bool(ctx.sku(line.sku()).get("product_enabled")))
                throw unavailable();
        }
    }
    public void sell(Locked ctx) {
        var first=ctx.reservations.values().stream().filter(r->"held".equals(r.status())).findFirst().orElseThrow(InventoryInput::state);
        requireDue(ctx,first.expiresAt());
        for(Line line:ctx.lines) {
            var r=ctx.reservations.get(line.id());
            if(r==null || !"held".equals(r.status())) continue;
            BigInteger seq=next(r.version());
            movement(ctx.store,ctx.skus.get(line.sku()),"sale",line.id(),seq,-r.qty(),-r.qty(),null);
            if(db.write("""
UPDATE inventory_reservation SET reservation_status='sold',row_version=row_version+1
WHERE store_id=? AND order_id=? AND order_item_id=? AND reservation_status='held'
""",ctx.store,ctx.order,line.id())!=1) throw state();
            ctx.reservations.put(line.id(),new Reservation(line.sku(),r.qty(),"sold",r.expiresAt(),seq));
        }
    }
    public void requireSold(Locked ctx,String itemId) {
        Line line=ctx.item(itemId);
        Reservation r=ctx.reservations.get(itemId);
        if(line.confirmed()==null||line.confirmed()<1||r==null||!"sold".equals(r.status())
                ||r.qty()!=line.confirmed()||!line.sku().equals(r.sku())) throw state();
    }
    public void restockReturn(Locked ctx,String itemId,String returnId,int resaleQty,Instant occurredAt) {
        requireSold(ctx,itemId);
        if(resaleQty<0) throw Fault.bad();
        if(resaleQty==0) return;
        var line=ctx.item(itemId);
        movement(ctx.store,ctx.skus.get(line.sku()),"return",returnId,1,resaleQty,0,occurredAt);
    }
    public String skuVersion(Locked ctx,String itemId) {
        return ctx.sku(ctx.item(itemId).sku()).get("row_version").toString();
    }

    public Map<String,Object> adjust(Actor actor,String sku,JsonNode input,String key,String requestId) {
        fields(input,"row_version","on_hand_inventory_qty","audit_reason");
        String version=version(input,"row_version"), note=reason(input,"audit_reason"), store=actor.store();
        int target=integer(input,"on_hand_inventory_qty",0);
        ObjectNode normalized=input.deepCopy(); normalized.put("audit_reason",note);
        var before=new LinkedHashMap<String,Object>();
        return writes.recorded(actor,store,"inventory.adjust",sku,key,Writes.CanonicalRequest.withReason(normalized,input, "audit_reason"),
                requestId,note,"product_sku",before,row->sku,()->before,()->{
            before.putAll(catalog.staffProduct(store,sku,true));
            versionMatches(version,before.get("row_version"));
            int prior=quantity(before.get("on_hand_inventory_qty")),held=quantity(before.get("reserved_inventory_qty"));
            if(target<held) throw unavailable();
            if(target==prior) return before;
            // Use a separate working snapshot: modifying the audit "before" would turn real edits into NOOPs.
            movement(store,new LinkedHashMap<>(before),"adjust",sku,version,target-prior,0,null);
            return catalog.staffProduct(store,sku,false);
        },row->{});
    }
}
