package com.newpet.boarding;

import static com.newpet.core.Data.*;
import static com.newpet.boarding.BoardingSupport.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import com.newpet.order.OrderViews;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class BoardingAdmission {
    private final Data db;
    private final Writes writes;
    private final OrderViews views;
    private final BoardingSupport support;
    BoardingAdmission(Data db, Writes writes, OrderViews views, BoardingSupport support) {
        this.db=db; this.writes=writes; this.views=views; this.support=support;
    }

    public Map<String,Object> create(Actor actor, JsonNode body, String key, String request) {
        fields(body,"customer_id","items");
        String customer=version(body,"customer_id"),store=actor.store();
        return writes.recorded(actor,store,"boarding.create",customer,key,body,request,null,"consumption_order",null,
                r -> ((Map<?,?>)r.get("order")).get("order_id").toString(),
                () -> admit(actor,customer,null,body.get("items")), r -> {});
    }

    private record Pet(String id, BigDecimal rate, Instant in, Instant expected, JsonNode intake, List<String> healthMedia) {}
    private Pet parse(JsonNode n, Instant now) {
        fields(n,"pet_id","item_original_unit_price","check_in_at","expected_checkout_at","boarding_admission_check_status",
                "boarding_admission_notes","boarding_admission_decision","boarding_location_label","boarding_belongings",
                "boarding_health_material_status","boarding_health_material_refs","special_care");
        String pet=version(n,"pet_id");
        BigDecimal rate=positiveMoney(n,"item_original_unit_price");
        Instant in=instant(text(n,"check_in_at",64)),expected=instant(text(n,"expected_checkout_at",64));
        if(in.isAfter(now) || !expected.isAfter(in)) throw new Fault(422,"CHECKOUT_TIME_INVALID");
        if(!n.has("boarding_admission_check_status") || !n.has("boarding_admission_decision"))
            throw new Fault(422,"CHECK_REQUIRED");
        String status=option(n,"boarding_admission_check_status",Set.of("no_obvious_issue","abnormal","unable_to_check"));
        option(n,"boarding_admission_decision",Set.of("accepted"));
        String note=optionalText(n,"boarding_admission_notes",500);
        if(!"no_obvious_issue".equals(status) && note==null) throw new Fault(422,"CHECK_REQUIRED");
        optionalText(n,"boarding_location_label",64); optionalText(n,"special_care",1000);
        if(n.has("boarding_health_material_status"))
            option(n,"boarding_health_material_status",Set.of("provided","not_provided","unverified"));
        if(n.has("boarding_belongings")) {
            var allowed=Set.of("food","bowl","bed","leash","toy","medicine");
            var unique=new HashSet<String>();
            for(var b:items(n.get("boarding_belongings"),0,6))
                if(!b.isTextual() || !allowed.contains(b.textValue()) || !unique.add(b.textValue())) throw Fault.bad();
        }
        ObjectNode intake=n.deepCopy(); intake.remove(List.of("pet_id","item_original_unit_price","check_in_at","expected_checkout_at"));
        return new Pet(pet,rate,in,expected,intake,ids(n,"boarding_health_material_refs"));
    }

    /** Called only during an explicit quick admission or under the original confirmed appointment's write lock. */
    public Map<String,Object> admit(Actor actor, String customer, String appointment, JsonNode suppliedPets) {
        String store=actor.store();
        if(appointment!=null && (suppliedPets==null || suppliedPets.isNull())) throw new Fault(422,"CHECK_REQUIRED");
        var pets=new ArrayList<Pet>(); var ids=new TreeSet<String>(ID_ORDER);
        Instant now=db.now();
        for(var node:items(suppliedPets,1,20)) {
            var pet=parse(node,now);
            if(!ids.add(pet.id())) throw Fault.bad();
            pets.add(pet);
        }
        db.one("SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=? FOR UPDATE",store,customer);
        if(appointment!=null) {
            var accepted=db.rows("""
SELECT appointment_revision_id FROM appointment_revision WHERE store_id=? AND customer_id=? AND appointment_id=?
 AND revision_status='accepted' ORDER BY appointment_revision_id DESC LIMIT 1 FOR UPDATE
""",store,customer,appointment);
            if (accepted.isEmpty()) throw new Fault(409, "STATE_CONFLICT");
            var revision=accepted.getFirst();
            var reserved=new HashSet<String>();
            db.rows("""
SELECT CAST(store_pet_id AS CHAR) pet_id FROM appointment_revision_item
WHERE store_id=? AND customer_id=? AND appointment_revision_id=? ORDER BY line_no FOR UPDATE
""",store,customer,revision.get("appointment_revision_id")).forEach(r->reserved.add(r.get("pet_id").toString()));
            if(!reserved.equals(ids)) throw new Fault(422,"CHECK_REQUIRED");
        }
        for(String pet:ids) {
            db.one("SELECT store_pet_id FROM store_pet WHERE store_id=? AND customer_id=? AND store_pet_id=? AND archived_at IS NULL FOR UPDATE",
                    store,customer,pet);
            if(!db.rows("SELECT boarding_id FROM boarding_stay WHERE store_id=? AND in_store_pet_guard=? FOR UPDATE",store,pet).isEmpty())
                throw new Fault(409,"STATE_CONFLICT");
        }
        db.write("""
INSERT INTO consumption_order(store_id,customer_id,appointment_id,order_type,order_status,source_channel,
 order_performance_staff_id,occurred_at,created_at) VALUES(?,?,?,'boarding','open',?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""",store,customer,appointment,appointment==null?"walk_in":"mini_program",actor.staff());
        String order=db.lastId();
        for(var pet:pets) {
            db.write("""
INSERT INTO consumption_order_item(store_id,order_id,customer_id,store_pet_id,item_kind,requested_quantity,
 item_original_unit_price,item_snapshot) VALUES(?,?,?,?,'boarding',1,?,JSON_OBJECT('item_name','寄养'))
""",store,order,customer,pet.id(),pet.rate());
            String line=db.lastId();
            db.write("""
INSERT INTO boarding_stay(store_id,order_id,customer_id,order_item_id,store_pet_id,boarding_status,
 check_in_at,expected_checkout_at,intake_details) VALUES(?,?,?,?,?,'in_store',?,?,?)
""",store,order,customer,line,pet.id(),utc(pet.in()),utc(pet.expected()),db.encode(pet.intake()));
            String stay=db.lastId();
            if(!pet.healthMedia().isEmpty()) support.media(store,"boarding_stay",stay,"boarding_health",pet.healthMedia());
            support.event(store,"boarding.checked_in",stay,"1",map("boarding_id",stay,"customer_id",customer));
        }
        if(appointment!=null) {
            // Unlike wash/groom conversion (which creates a not-started service), this action already
            // records actual arrival. Fulfil only the original appointment, never the open consumption order.
            db.write("""
UPDATE appointment_revision SET revision_status='superseded' WHERE store_id=? AND appointment_id=?
 AND revision_kind='change' AND revision_status='pending'
""",store,appointment);
            db.write("""
UPDATE appointment SET appointment_status='completed',appointment_version=appointment_version+1
WHERE store_id=? AND appointment_id=? AND appointment_status='confirmed'
""",store,appointment);
        }
        // The order has no settlement until one or more pets actually leave.
        return views.detail(store,order,null);
    }
}
