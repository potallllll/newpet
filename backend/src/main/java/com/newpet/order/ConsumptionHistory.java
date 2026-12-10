package com.newpet.order;

import static com.newpet.core.Data.*;
import com.newpet.auth.Sessions.Actor;
import com.newpet.core.*;
import com.newpet.coupon.InviteClaimHistory;
import com.newpet.wallet.Wallets;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.*;
import org.springframework.stereotype.Component;

/** A read projection; it is not an order, payment, coupon or refund writer. */
@Component
public class ConsumptionHistory {
    private static final Set<String> TYPES = Set.of("wash_groom", "independent_care", "boarding", "product");
    private final Data db;
    private final Wallets wallets;
    private final Pages pages;
    private final OrderViews orders;
    private final InviteClaimHistory claims;

    ConsumptionHistory(Data db, Wallets wallets, Pages pages, OrderViews orders, InviteClaimHistory claims) {
        this.db = db;
        this.wallets = wallets;
        this.pages = pages;
        this.orders = orders;
        this.claims = claims;
    }

    record Position(Instant at, int rank, String id) {
        static Position unpack(String value) {
            String raw;
            try { raw = new String(Base64.getUrlDecoder().decode(value), StandardCharsets.US_ASCII); }
            catch (IllegalArgumentException malformed) { throw Fault.bad(); }
            var fields = raw.split("~", -1);
            if (fields.length != 3 || !Set.of("0", "1").contains(fields[1])) throw Fault.bad();
            var time = instant(fields[0]);
            if (!time.toString().equals(fields[0])) throw Fault.bad();
            return new Position(time, Integer.parseInt(fields[1]), Data.id(fields[2]));
        }
        String packed() {
            return Base64.getUrlEncoder().withoutPadding().encodeToString(
                    (at + "~" + rank + "~" + id).getBytes(StandardCharsets.US_ASCII));
        }
    }

    // SQL orders losslessly by the UNSIGNED database key, never its displayed decimal string.
    private static String seek(Position after, String time, int rank, String key, List<Object> args) {
        if (after == null) return "";
        args.add(utc(after.at));
        if (rank != after.rank) return " AND " + time + (rank < after.rank ? "<=?" : "<?");
        args.add(after.id);
        return " AND (" + time + "," + key + ") < (?,CAST(? AS UNSIGNED))";
    }

    public Map<String,Object> list(Actor actor, String store, String type, String cursor, int size) {
        if (type != null && !TYPES.contains(type)) throw Fault.bad();
        String customer = wallets.ownCustomer(actor, store);
        String scope = "customer-consumption-history/v1/" + actor.audience() + "/" + actor.user() + "/"
                + store + "/" + customer + "/" + (type == null ? "all" : type) + "/time-rank-uint/v1";
        var after = cursor == null ? null : Position.unpack(pages.verifiedPosition(cursor, scope));
        if (customer == null) return map("items", List.of(), "next_cursor", null);

        var args = new ArrayList<Object>(List.of(store, customer, actor.user()));
        String q = """
            SELECT o.order_id AS raw_id,o.created_at AS happened_at,1 AS kind
            FROM consumption_order o JOIN store_customer c ON c.store_id=o.store_id AND c.customer_id=o.customer_id
            WHERE o.store_id=CAST(? AS UNSIGNED) AND o.customer_id=CAST(? AS UNSIGNED)
              AND c.platform_user_id=CAST(? AS UNSIGNED) AND c.binding_state='bound'
            """;
        if (type != null) { q += " AND o.order_type=?"; args.add(type); }
        q += seek(after, "o.created_at", 1, "o.order_id", args)
                + " ORDER BY o.created_at DESC,o.order_id DESC LIMIT ?";
        args.add(size + 1);
        if (type == null) {
            args.addAll(List.of(store, customer, actor.user()));
            String c = "SELECT i.coupon_instance_id AS raw_id,i.valid_from AS happened_at,0 AS kind "
                    + InviteClaimHistory.OWN_FROM
                    + seek(after, "i.valid_from", 0, "i.coupon_instance_id", args)
                    + " ORDER BY i.valid_from DESC,i.coupon_instance_id DESC LIMIT ?";
            args.add(size + 1);
            q = "(" + q + ") UNION ALL (" + c + ")";
        }
        args.add(size + 1);
        var keys = db.rows("SELECT CAST(f.raw_id AS CHAR) fact_id,f.happened_at,f.kind FROM (" + q
                + ") f ORDER BY f.happened_at DESC,f.kind DESC,f.raw_id DESC LIMIT ?", args.toArray());
        var positions = keys.stream().map(r -> new Position(instant((String)r.get("happened_at")),
                ((Number)r.get("kind")).intValue(), (String)r.get("fact_id"))).toList();
        var shown = positions.subList(0, Math.min(size, positions.size()));
        var orderIds = shown.stream().filter(k -> k.rank==1).map(Position::id).toList();
        var claimIds = shown.stream().filter(k -> k.rank==0).map(Position::id).toList();
        var orderRows = orders.historyOrders(store, customer, actor.user(), orderIds);
        var claimRows = claims.read(store, customer, actor.user(), claimIds);
        var items = new ArrayList<Map<String,Object>>();
        for (var k : shown) {
            var row = (k.rank==1 ? orderRows : claimRows).get(k.id);
            if (row == null) throw Fault.unavailable();
            items.add(k.rank==1 ? map("history_type","order","order",row) : row);
        }
        String next = positions.size()>size ? pages.cursor(shown.getLast().packed(),scope) : null;
        return map("items",items,"next_cursor",next);
    }
}
