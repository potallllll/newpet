package com.newpet.order;

import static com.newpet.core.Data.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import com.newpet.core.Writes;
import com.newpet.inventory.ProductsBrowseCart;
import com.newpet.inventory.SaleInventory;
import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import org.springframework.stereotype.Component;

/** Product orders share the original order root with payments, waivers and expiration. */
@Component
public class ProductOrders {
    private static final BigDecimal ZERO = new BigDecimal("0.00");
    private static final BigDecimal MAX_MONEY = new BigDecimal("99999999999999999.99");
    private static final Set<Integer> HOLD_HOURS = Set.of(2, 6, 12, 24, 48);
    private final Data db;
    private final Writes writes;
    private final OrderViews views;
    private final ProductsBrowseCart carts;
    private final SaleInventory inventory;

    ProductOrders(Data db, Writes writes, OrderViews views, ProductsBrowseCart carts, SaleInventory inventory) {
        this.db = db;
        this.writes = writes;
        this.views = views;
        this.carts = carts;
        this.inventory = inventory;
    }

    private record RequestLine(String sku, int qty) {}
    private record Selection(Map<String, Integer> quantities, BigDecimal original, boolean changed) {}
    record ExpiryCandidate(String store, String order, String version, Object deadline) {}

    private static Fault conflict() {
        return new Fault(409, "STATE_CONFLICT");
    }

    private static Fault stockUnavailable() {
        return new Fault(422, "INVENTORY_UNAVAILABLE");
    }

    private static void expectVersion(Map<String, Object> root, String version) {
        if (!version.equals(root.get("order_amount_version"))) throw new Fault(409, "VERSION_CONFLICT");
    }

    private static int qty(JsonNode input, String key, int min) {
        var n = input.path(key);
        if (!n.isIntegralNumber() || !n.canConvertToInt() || n.intValue() < min) throw Fault.bad();
        return n.intValue();
    }

    private static JsonNode array(JsonNode body, String key) {
        var rows = body.path(key);
        if (!rows.isArray() || rows.isEmpty() || rows.size() > 100) throw Fault.bad();
        return rows;
    }

    private static List<RequestLine> inputLines(JsonNode input) {
        var lines = new ArrayList<RequestLine>();
        for (var line : array(input, "items")) {
            fields(line, "sku_id", "requested_quantity");
            lines.add(new RequestLine(version(line, "sku_id"), qty(line, "requested_quantity", 1)));
        }
        return lines;
    }

    private static Map<String, Integer> quantities(JsonNode input) {
        var quantities = new LinkedHashMap<String, Integer>();
        for (var line : array(input, "items")) {
            fields(line, "order_item_id", "confirmed_quantity");
            if (quantities.put(version(line, "order_item_id"), qty(line, "confirmed_quantity", 0)) != null)
                throw Fault.bad();
        }
        return quantities;
    }

    private static String optionalNote(JsonNode body) {
        if (!body.has("cart_note")) return null;
        var n = body.path("cart_note");
        if (!n.isTextual() || n.textValue().isEmpty() || n.textValue().codePointCount(0, n.textValue().length()) > 500)
            throw Fault.bad();
        return n.textValue();
    }

    private static Selection select(SaleInventory.Locked stock, Map<String, Integer> proposed) {
        var desired = new LinkedHashMap<String, Integer>();
        var unmatched = new LinkedHashMap<>(proposed);
        BigDecimal total = ZERO;
        boolean changed = false;
        for (var line : stock.lines()) {
            // Preserve unmentioned lines. This endpoint can only reduce the quantity of the original SKU.
            int current = line.confirmed() == null ? line.requested() : line.confirmed();
            Integer wanted = unmatched.remove(line.id());
            int quantity = wanted == null ? current : wanted;
            if (quantity > current) throw Fault.bad();
            desired.put(line.id(), quantity);
            total = total.add(line.unitPrice().multiply(BigDecimal.valueOf(quantity)));
            changed |= quantity != current;
        }
        if (!unmatched.isEmpty()) throw Fault.missing();
        if (total.compareTo(MAX_MONEY) > 0) throw Fault.bad();
        return new Selection(desired, total, changed);
    }

    static Instant holdDeadline(JsonNode rule, Instant confirmedAt) {
        if (!rule.isObject() || !rule.path("kind").isTextual()) throw Fault.unavailable();
        if ("never".equals(rule.path("kind").textValue()) && rule.size() == 1) return null;
        var hours = rule.path("value");
        if (!"hours".equals(rule.path("kind").textValue()) || rule.size() != 2
                || !hours.isIntegralNumber() || !hours.canConvertToInt() || !HOLD_HOURS.contains(hours.intValue()))
            throw Fault.unavailable(); // Never silently turn an invalid imported rule into an unlimited hold.
        return confirmedAt.plus(Duration.ofHours(hours.intValue()));
    }

    private Instant expiryFor(String store, Instant now) {
        return holdDeadline(db.decode(db.one("SELECT product_hold_rule FROM store WHERE store_id=? FOR SHARE",
                store).get("product_hold_rule")), now);
    }

    private String createHeader(String store, String customer, String attribution, String source, String status, boolean snack) {
        db.write("""
INSERT INTO consumption_order(store_id,customer_id,order_type,order_status,source_channel,
  order_performance_staff_id,business_scenario,occurred_at,created_at)
VALUES(?,?,'product',?,?,?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""", store, customer, status, source, attribution, snack ? "boarding_feed" : "normal");
        return db.lastId();
    }

    private void createLines(String store, String customer, String order, List<RequestLine> lines, String note, boolean snack) {
        var skus = inventory.lockSkus(store, lines.stream().map(RequestLine::sku).toList());
        var quantityBySku = new LinkedHashMap<String, Long>();
        BigDecimal total = ZERO;
        for (var line : lines) {
            var p = skus.get(line.sku());
            if (p == null) throw Fault.missing();
            if (!Boolean.TRUE.equals(p.get("product_enabled"))
                    || (snack && !Boolean.TRUE.equals(p.get("boarding_feed_enabled")))) throw conflict();
            long requested = quantityBySku.merge(line.sku(), (long) line.qty(), Long::sum);
            if (requested > ((Number) p.get("available_inventory_qty")).longValue()) throw stockUnavailable();
            total = total.add(((BigDecimal) p.get("sale_price")).multiply(BigDecimal.valueOf(line.qty())));
        }
        if (total.compareTo(MAX_MONEY) > 0) throw Fault.bad();
        boolean first = true;
        for (var line : lines) {
            var p = skus.get(line.sku());
            var snapshot = map("product_id", p.get("product_id"), "product_name", p.get("product_name"),
                    "spec_label", p.get("spec_label"), "sku_id", line.sku());
            // The frozen order response does not expose cart_note. Retain it in the original facts,
            // not in the public receipt/outbox. There is only one note per order.
            if (first && note != null) snapshot.put("cart_note", note);
            first = false;
            db.write("""
INSERT INTO consumption_order_item(store_id,order_id,customer_id,sku_id,item_kind,requested_quantity,
  item_original_unit_price,item_snapshot)
VALUES(?,?,?,?,'product',?,?,?)
""", store, order, customer, line.sku(), line.qty(), p.get("sale_price"), db.encode(snapshot));
        }
    }

    private void requireActiveAttribution(String store, String staff) {
        db.one("""
SELECT 1 active FROM active_staff_membership m
JOIN staff s ON s.store_id=m.store_id AND s.staff_id=m.staff_id
JOIN platform_user u ON u.platform_user_id=m.platform_user_id
WHERE m.store_id=? AND m.staff_id=? AND s.staff_status='active' AND u.account_status='active' FOR SHARE
""", store, staff);
    }

    private Map<String, Object> root(String store, String order) {
        return db.one("""
SELECT CAST(customer_id AS CHAR) customer_id,order_status,order_hold_expires_at,
       CAST(order_amount_version AS CHAR) order_amount_version
FROM consumption_order o WHERE o.store_id=? AND o.order_id=? AND o.order_type='product'
  AND
""" + ProductScenarios.ALLOWED + " FOR UPDATE OF o", store, order);
    }

    private Map<String, Object> wholeSettlement(String store, String order) {
        return db.rows("""
SELECT CAST(settlement_id AS CHAR) settlement_id,settlement_status,original_receivable_amount,final_receivable_amount
FROM order_settlement WHERE store_id=? AND order_id=? AND settlement_scope='whole_order' FOR UPDATE
""", store, order).stream().findFirst().orElse(null);
    }

    private static String settlementId(Map<String, Object> settlement) {
        return settlement.get("settlement_id").toString();
    }

    private boolean uncollected(String store, String order, Map<String, Object> settlement) {
        if (settlement != null && !"pending".equals(settlement.get("settlement_status"))) return false;
        return db.rows("SELECT 1 FROM payment_record WHERE store_id=? AND order_id=? LIMIT 1", store, order).isEmpty();
    }

    private void updateSettlement(String store, String order, Map<String, Object> settlement,
                                  BigDecimal original, BigDecimal finalAmount) {
        if (settlement == null) {
            db.write("""
INSERT INTO order_settlement(store_id,order_id,settlement_scope,settlement_status,
  original_receivable_amount,final_receivable_amount,created_at)
VALUES(?,?,'whole_order','pending',?,?,UTC_TIMESTAMP(3))
""", store, order, original, finalAmount);
        } else {
            db.write("""
UPDATE order_settlement SET original_receivable_amount=?,final_receivable_amount=?
WHERE store_id=? AND order_id=? AND settlement_id=?
""", original, finalAmount, store, order, settlementId(settlement));
        }
    }

    private void open(String store, String order, String attribution, Instant deadline, boolean advanceVersion) {
        db.write("""
UPDATE consumption_order SET order_status='open',order_performance_staff_id=?,order_hold_expires_at=?,
       order_amount_version=order_amount_version+? WHERE store_id=? AND order_id=?
""", attribution, deadline == null ? null : utc(deadline), advanceVersion ? 1 : 0, store, order);
    }

    private void advance(String store, String order) {
        db.write("UPDATE consumption_order SET order_amount_version=order_amount_version+1 WHERE store_id=? AND order_id=?",
                store, order);
    }

    private void setQuantities(SaleInventory.Locked stock, Selection selected, String store, String order, boolean complete) {
        for (var line : stock.lines()) {
            int quantity = selected.quantities().get(line.id());
            int current = line.confirmed() == null ? line.requested() : line.confirmed();
            if (!complete && quantity == current) continue;
            db.write("""
UPDATE consumption_order_item SET confirmed_quantity=?,item_original_amount=?
WHERE store_id=? AND order_id=? AND order_item_id=?
""", quantity, line.unitPrice().multiply(BigDecimal.valueOf(quantity)), store, order, line.id());
        }
    }

    private List<Map<String, Object>> lockCoupon(String store, String order) {
        return db.rows("""
SELECT coupon_instance_id FROM coupon_settlement_lock WHERE store_id=? AND order_id=?
ORDER BY coupon_instance_id FOR UPDATE
""", store, order);
    }

    private void terminate(String store, String order, Map<String, Object> settlement, String status) {
        // Restore the pre-coupon amount only for authentic quote receipts tied to the exact lock.
        // Legacy fixture/other entitlement locks have no receipt and keep their original price.
        if (settlement != null) db.write("""
UPDATE order_settlement s JOIN coupon_settlement_lock l ON l.store_id=s.store_id AND l.order_id=s.order_id
 AND l.settlement_id=s.settlement_id AND l.entitlement_kind='coupon'
JOIN audit_log a ON a.store_id=s.store_id AND a.object_type='order_settlement' AND a.object_id=CAST(s.settlement_id AS CHAR)
 AND a.action_key='settlement.coupon_lock' AND a.new_state->>'$.nonce'=HEX(l.lock_token)
SET s.final_receivable_amount=CAST(a.new_state->>'$.restore_amount' AS DECIMAL(19,2))
WHERE s.store_id=? AND s.order_id=? AND s.settlement_id=? AND s.settlement_status='pending'
""", store, order, settlementId(settlement));
        if (settlement != null) db.write("""
UPDATE order_settlement SET settlement_status='cancelled',
  order_hold_released_at=IF(is_on_hold,UTC_TIMESTAMP(3),order_hold_released_at),is_on_hold=FALSE
WHERE store_id=? AND order_id=? AND settlement_id=?
""", store, order, settlementId(settlement));
        db.write("DELETE FROM coupon_settlement_lock WHERE store_id=? AND order_id=?", store, order);
        db.write("""
UPDATE consumption_order SET order_status=?,order_amount_version=order_amount_version+1
WHERE store_id=? AND order_id=?
""", status, store, order);
    }

    private void event(String action, String store, String order) {
        var row = db.one("""
SELECT CAST(customer_id AS CHAR) customer_id,CAST(order_amount_version AS CHAR) version
FROM consumption_order WHERE store_id=? AND order_id=?
""", store, order);
        db.write("""
INSERT INTO outbox_event(store_id,stable_event_key,event_type,subject_id,event_payload,next_attempt_at,created_at)
VALUES(?,?,?,?,?,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3))
""", store, action + ":" + order + ":" + row.get("version"), action, order,
                db.encode(map("store_id", store, "order_id", order, "customer_id", row.get("customer_id"),
                        "order_amount_version", row.get("version"))));
    }

    private static String orderId(Map<String, Object> response) {
        return ((Map<?, ?>) response.get("order")).get("order_id").toString();
    }

    private static Object canonicalReason(JsonNode input, String why) {
        var canonical = ((ObjectNode) input).deepCopy();
        if (why == null) canonical.remove("audit_reason");
        else canonical.put("audit_reason", why);
        return Writes.CanonicalRequest.withReason(canonical, input, "audit_reason");
    }

    public Map<String, Object> submit(Actor actor, String store, JsonNode body, String key, String requestId) {
        return submit(actor, store, null, body, key, requestId);
    }

    public Map<String, Object> submitBoardingSnack(Actor actor, String store, String boarding, JsonNode body,
                                                   String key, String requestId) {
        return submit(actor, store, boarding, body, key, requestId);
    }

    private record SnackStay(String customer, String status) {}

    private SnackStay lockOwnSnackStay(Actor actor, String store, String boarding) {
        db.one("SELECT store_id FROM store WHERE store_id=? AND store_status='active' FOR SHARE", store);
        // Locate with the same ownership proof as BoardingViews.CUSTOMER. Do not create a
        // customer binding or match a pet by phone. Only current locks below are authoritative.
        var candidate = db.one("""
SELECT CAST(b.store_pet_id AS CHAR) pet, CAST(b.customer_id AS CHAR) customer
FROM boarding_stay b
 JOIN store_customer c ON c.store_id=b.store_id AND c.customer_id=b.customer_id
 JOIN store_pet p ON p.store_id=b.store_id AND p.customer_id=b.customer_id AND p.store_pet_id=b.store_pet_id
 AND p.owner_platform_user_id=c.platform_user_id AND p.owner_pet_id IS NOT NULL
WHERE b.store_id=? AND b.boarding_id=? AND c.binding_state='bound' AND c.platform_user_id=?
""", store, boarding, actor.user());
        String customer = candidate.get("customer").toString(), pet = candidate.get("pet").toString();
        // Keep admission's customer -> pet -> stay order. Ownership facts are read-only
        // and held shared, so a notice worker may read them without a reverse S/X lock edge.
        // Checkout takes its own order -> stay; this path never locks the lodging order.
        // Relationship inserts reference the already locked stay and the NEW product order.
        db.one("""
SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=? AND
 platform_user_id=? AND binding_state='bound' FOR SHARE
""", store, customer, actor.user());
        db.one("""
SELECT store_pet_id FROM store_pet WHERE store_id=? AND customer_id=? AND store_pet_id=?
 AND owner_platform_user_id=? AND owner_pet_id IS NOT NULL FOR SHARE
""", store, customer, pet, actor.user());
        var locked = db.one("""
SELECT boarding_status FROM boarding_stay
WHERE store_id=? AND boarding_id=? AND customer_id=? AND store_pet_id=? FOR UPDATE
""", store, boarding, customer, pet);
        return new SnackStay(customer, (String) locked.get("boarding_status"));
    }

    private Map<String, Object> submit(Actor actor, String store, String boarding, JsonNode body, String key, String requestId) {
        if (body == null || !body.isObject()) throw Fault.bad();
        boolean fromCart = body.has("cart_id");
        fields(body, fromCart ? new String[]{"cart_id", "row_version", "cart_note"} : new String[]{"items", "cart_note"});
        String cartId = fromCart ? version(body, "cart_id") : null;
        String expected = fromCart ? version(body, "row_version") : null;
        var direct = fromCart ? List.<RequestLine>of() : inputLines(body);
        String suppliedNote = optionalNote(body);
        SnackStay stay = boarding == null ? null : lockOwnSnackStay(actor, store, boarding);
        String customer = stay == null ? carts.customerForWrite(actor, store) : stay.customer();
        // The lock revalidates ownership for every replay. Only a new mutation checks
        // in_store; a committed response remains available after checkout or cart clearing.
        var receipt = writes.recorded(actor, store, "product.request", boarding, key, body, requestId, null,
                "consumption_order", null, ProductOrders::orderId, () -> {
            if (stay != null && !"in_store".equals(stay.status())) throw conflict();
            var selected = direct;
            String note = suppliedNote;
            if (fromCart) {
                var cart = carts.lockForSubmit(store, customer, cartId, expected);
                var lines = new ArrayList<RequestLine>();
                for (Object entry : (List<?>) cart.get("items")) {
                    var item = (Map<?, ?>) entry;
                    lines.add(new RequestLine((String) item.get("sku_id"), ((Number) item.get("cart_quantity")).intValue()));
                }
                if (lines.isEmpty() || lines.size() > 100) throw conflict();
                if (note == null) note = (String) cart.get("cart_note");
                selected = lines;
            }
            String order = createHeader(store, customer, null, "mini_program", "requested", stay != null);
            createLines(store, customer, order, selected, note, stay != null);
            if (stay != null) {
                db.write("""
INSERT INTO boarding_product_order (store_id,order_id,boarding_id,customer_id,business_scenario)
VALUES (?,?,?,?,'boarding_feed')
""", store, order, boarding, customer);
            }
            if (fromCart) carts.clearSubmitted(store, customer, cartId);
            return views.detail(store, order, actor.user());
        }, result -> event("product.request", store, orderId(result)));
        if (stay != null) {
            // Exact historical association, in addition to the current owner lock above.
            db.one("""
SELECT order_id FROM boarding_product_order WHERE store_id=? AND order_id=?
 AND boarding_id=? AND customer_id=? AND business_scenario='boarding_feed'
""", store, orderId(receipt), boarding, customer);
            return receipt;
        }
        // Revalidate the relationship on replay; an old historical receipt isn't authority by itself.
        db.one("""
SELECT o.order_id FROM consumption_order o JOIN store_customer c ON c.store_id=o.store_id AND c.customer_id=o.customer_id
WHERE o.store_id=? AND o.order_id=? AND c.customer_id=? AND c.platform_user_id=? AND c.binding_state='bound' FOR SHARE
""", store, orderId(receipt), customer, actor.user());
        return receipt;
    }

    public Map<String, Object> counter(Actor actor, JsonNode body, String key, String requestId) {
        fields(body, "customer_id", "items", "final_receivable_amount");
        String store = actor.store(), customer = body.hasNonNull("customer_id") ? version(body, "customer_id") : null;
        var items = inputLines(body);
        var finalAmount = money(body, "final_receivable_amount");
        return writes.recorded(actor, store, "product.counter", null, key, body, requestId, null,
                "consumption_order", null, ProductOrders::orderId, () -> {
            if (customer != null) db.one("SELECT customer_id FROM store_customer WHERE store_id=? AND customer_id=? FOR SHARE",
                    store, customer);
            String order = createHeader(store, customer, actor.staff(), "walk_in", "open", false);
            createLines(store, customer, order, items, null, false);
            var stock = inventory.lock(store, order);
            var selected = select(stock, Map.of());
            Instant deadline = expiryFor(store, db.now());
            inventory.reserve(stock, selected.quantities(), deadline);
            setQuantities(stock, selected, store, order, true);
            updateSettlement(store, order, null, selected.original(), finalAmount);
            open(store, order, actor.staff(), deadline, false);
            return views.detail(store, order, null);
        }, result -> event("product.counter", store, orderId(result)));
    }

    public Map<String, Object> confirm(Actor actor, String order, JsonNode body, String key, String requestId) {
        fields(body, "order_amount_version", "order_performance_staff_id", "items", "final_receivable_amount", "audit_reason");
        String store = actor.store(), expected = version(body, "order_amount_version");
        String assignee = version(body, "order_performance_staff_id"), why = reason(body, "audit_reason");
        var input = quantities(body);
        var finalAmount = money(body, "final_receivable_amount");
        var before = new LinkedHashMap<String, Object>();
        return writes.recorded(actor, store, "product.confirm", order, key, canonicalReason(body, why), requestId, why,
                "consumption_order", before, ProductOrders::orderId, () -> {
            var root = root(store, order);
            var settlement = wholeSettlement(store, order);
            expectVersion(root, expected);
            if (!"requested".equals(root.get("order_status")) || !uncollected(store, order, settlement)) throw conflict();
            requireActiveAttribution(store, assignee);
            var stock = inventory.lock(store, order);
            inventory.requireUnreserved(stock);
            var selected = select(stock, input);
            before.putAll(views.detail(store, order, null));
            if (selected.quantities().values().stream().allMatch(quantity -> quantity == 0)) {
                lockCoupon(store, order);
                setQuantities(stock, selected, store, order, true);
                terminate(store, order, settlement, "cancelled");
                event("product.cancel", store, order);
            } else {
                var deadline = expiryFor(store, db.now());
                inventory.reserve(stock, selected.quantities(), deadline);
                if (!lockCoupon(store, order).isEmpty()) throw new Fault(422, "COUPON_UNAVAILABLE");
                setQuantities(stock, selected, store, order, true);
                updateSettlement(store, order, settlement, selected.original(), finalAmount);
                open(store, order, assignee, deadline, true);
                event("product.confirm", store, order);
            }
            return views.detail(store, order, null);
        }, ignored -> {});
    }

    public Map<String, Object> edit(Actor actor, String order, JsonNode body, String key, String requestId) {
        fields(body, "order_amount_version", "items", "final_receivable_amount", "audit_reason");
        String store = actor.store(), expected = version(body, "order_amount_version"), why = reason(body, "audit_reason");
        var proposed = quantities(body);
        var supplied = body.has("final_receivable_amount") ? money(body, "final_receivable_amount") : null;
        var before = new LinkedHashMap<String, Object>();
        return writes.recorded(actor, store, "product.edit", order, key, canonicalReason(body, why), requestId, why,
                "consumption_order", before, ProductOrders::orderId, () -> before, () -> {
            var root = root(store, order);
            var settlement = wholeSettlement(store, order);
            expectVersion(root, expected);
            boolean open = "open".equals(root.get("order_status"));
            if ((!open && !"requested".equals(root.get("order_status"))) || (open && settlement == null)
                    || !uncollected(store, order, settlement)) throw conflict();
            if (!open && supplied != null) throw conflict();
            var stock = inventory.lock(store, order);
            if (open) inventory.requireDue(stock, root.get("order_hold_expires_at"));
            else inventory.requireUnreserved(stock);
            var selected = select(stock, proposed);
            before.putAll(views.detail(store, order, null));
            boolean empty = selected.quantities().values().stream().allMatch(quantity -> quantity == 0);
            BigDecimal previousFinal = settlement == null ? null : (BigDecimal) settlement.get("final_receivable_amount");
            BigDecimal previousOriginal = settlement == null ? null : (BigDecimal) settlement.get("original_receivable_amount");
            BigDecimal finalAmount = supplied;
            if (finalAmount == null) {
                // Leave a previous explicit repricing intact. Otherwise the unadjusted total follows quantity.
                finalAmount = previousFinal != null && !previousFinal.equals(previousOriginal) ? previousFinal : selected.original();
            }
            boolean changesPrice = supplied != null && (previousFinal == null || supplied.compareTo(previousFinal) != 0);
            if (!empty && !selected.changed() && !changesPrice) return before;
            if (open) inventory.resize(stock, selected.quantities());
            boolean couponLocked = !lockCoupon(store, order).isEmpty();
            if (couponLocked && !empty) throw new Fault(422, "COUPON_UNAVAILABLE");
            setQuantities(stock, selected, store, order, empty);
            if (empty) {
                terminate(store, order, settlement, "cancelled");
                event("product.cancel", store, order);
            } else {
                if (open) updateSettlement(store, order, settlement, selected.original(), finalAmount);
                advance(store, order);
                if (selected.changed()) event("product.edit", store, order);
            }
            return views.detail(store, order, null);
        }, ignored -> {});
    }

    public Map<String, Object> cancel(Actor actor, String order, JsonNode body, String key, String requestId) {
        fields(body, "order_amount_version", "audit_reason");
        String store = actor.store(), expected = version(body, "order_amount_version"), why = reason(body, "audit_reason");
        var before = new LinkedHashMap<String, Object>();
        return writes.recorded(actor, store, "product.cancel", order, key, canonicalReason(body, why), requestId, why,
                "consumption_order", before, ProductOrders::orderId, () -> {
            var root = root(store, order);
            var settlement = wholeSettlement(store, order);
            expectVersion(root, expected);
            boolean requested = "requested".equals(root.get("order_status"));
            if ((!requested && (!"open".equals(root.get("order_status")) || settlement == null))
                    || !uncollected(store, order, settlement))
                throw conflict();
            var stock = inventory.lock(store, order);
            before.putAll(views.detail(store, order, null));
            if (requested) inventory.requireUnreserved(stock);
            else inventory.release(stock);
            lockCoupon(store, order);
            terminate(store, order, settlement, "cancelled");
            return views.detail(store, order, null);
        }, result -> event("product.cancel", store, order));
    }

    public Map<String, Object> recordReturn(Actor actor, String order, JsonNode body, String key, String requestId) {
        fields(body, "order_amount_version", "order_item_id", "returned_qty", "resale_qty", "received_at");
        String store = actor.store(), expected = version(body, "order_amount_version");
        String item = version(body, "order_item_id");
        int returned = qty(body, "returned_qty", 1), resale = qty(body, "resale_qty", 0);
        if (resale > returned) throw Fault.bad();
        Instant received = instant(text(body, "received_at", 48));
        var receivedUtc = utc(received);
        if (receivedUtc.getYear() < 1000 || receivedUtc.getYear() > 9999) throw Fault.bad();
        var before = new LinkedHashMap<String, Object>();
        return writes.recorded(actor, store, "product.return", order, key, body, requestId, null, "product_return", before,
                result -> result.get("product_return_id").toString(), () -> {
            var root = root(store, order);
            var settlement = wholeSettlement(store, order);
            expectVersion(root, expected);
            if (!"completed".equals(root.get("order_status")) || settlement == null
                    || !Set.of("paid", "waived").contains(settlement.get("settlement_status"))) throw conflict();
            var stock = inventory.lock(store, order);
            var line = stock.lines().stream().filter(row -> item.equals(row.id())).findFirst().orElseThrow(Fault::missing);
            inventory.requireSold(stock, item);
            long prior = ((Number) db.one("""
SELECT COALESCE(SUM(returned_qty),0) total FROM product_return
WHERE store_id=? AND order_id=? AND order_item_id=?
""", store, order, item).get("total")).longValue();
            if (received.isAfter(db.now())) throw Fault.bad();
            if (line.confirmed() == null || prior + returned > line.confirmed())
                throw new Fault(422, "BUSINESS_RULE_VIOLATION");
            before.putAll(map("order_id", order, "order_item_id", item, "sku_id", line.sku(),
                    "returned_qty", prior, "on_hand_inventory_qty", stock.sku(line.sku()).get("on_hand_inventory_qty")));
            db.write("""
INSERT INTO product_return(store_id,order_id,order_item_id,sku_id,returned_qty,resale_qty,received_at,
  recorded_at,received_by_staff_id)
VALUES(?,?,?,?,?,?,?,UTC_TIMESTAMP(3),?)
""", store, order, item, line.sku(), returned, resale, receivedUtc, actor.staff());
            String returnId = db.lastId();
            if (resale != 0) inventory.restockReturn(stock, item, returnId, resale, received);
            return map("product_return_id", returnId, "order_id", order, "sku_id", line.sku(), "returned_qty", returned,
                    "resale_qty", resale, "row_version", inventory.skuVersion(stock, item));
        }, ignored -> {});
    }

    void expire(ExpiryCandidate candidate) {
        String store = candidate.store(), order = candidate.order();
        Map<String, Object> root;
        try {
            root = root(store, order);
        } catch (Fault missing) {
            if (missing.status == 404) return;
            throw missing;
        }
        if (!"open".equals(root.get("order_status")) || !candidate.version().equals(root.get("order_amount_version"))
                || !Objects.equals(candidate.deadline(), root.get("order_hold_expires_at"))) return;
        var settlement = wholeSettlement(store, order);
        if (settlement == null || !uncollected(store, order, settlement)) return;
        var stock = inventory.lock(store, order);
        if (!inventory.expiredHeld(stock, root.get("order_hold_expires_at"))) return;
        var before = views.detail(store, order, null);
        inventory.release(stock);
        lockCoupon(store, order);
        terminate(store, order, settlement, "expired");
        var after = views.detail(store, order, null);
        db.write("""
INSERT INTO audit_log(store_id,actor_type,actor_id,action_key,object_type,object_id,old_state,new_state,
  audit_reason,related_request_id,audit_created_at)
VALUES(?,'system',0,'product.expire','consumption_order',?,?,?,'product_hold_deadline_elapsed',UUID(),UTC_TIMESTAMP(3))
""", store, order, db.encode(before), db.encode(after));
        event("product.expire", store, order);
    }
}
