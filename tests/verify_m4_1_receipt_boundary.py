"""Receipt compatibility diagnostics for the pre-M4 application, not a recovery writer.

The CLI only creates disposable services through verify_k2. No external target, credentials,
receipts or evidence files are accepted. The intentionally incomplete row shapes below
are counterexamples; they are NOT recovered sales, trusted M4 facts or production data.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
import subprocess
import sys
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, install_opener, ProxyHandler

from jsonschema import Draft202012Validator, FormatChecker

from c2_fixture import iso, literal, timestamp
from verify_k2 import OPS, SPEC, main
from verify_m3_1_b import STORE, eventually, order_id
from verify_m3_2_c2 import C2, LOCAL


def check(condition, why):
    if not condition:
        raise AssertionError(why)


def exercise(base, sql):
    url = urlsplit(base)
    check(url.scheme == "http" and url.hostname == "127.0.0.1" and url.port
          and url.path == "/api/v1" and not (url.username or url.password or url.query or url.fragment),
          "only the test harness's private loopback is allowed")
    check(sql("SELECT DATABASE()") == "newpet_dev", "wrong disposable fixture")
    check(sql("SELECT (SELECT COUNT(*) FROM payment_record),"
              "(SELECT COUNT(*) FROM external_collection_evidence),"
              "(SELECT COUNT(*) FROM refund_record)") == "0\t0\t0",
          "a fresh, migrated, synthetic database is required")
    # Only the newly seeded store, not the historical bulk backfill helper in Shop.
    if sql(f"SELECT COUNT(*) FROM product_category WHERE store_id={STORE} AND product_category_is_fallback") == "0":
        sql(f"INSERT INTO product_category(store_id,product_category_name,product_category_sort_order,"
            f"product_category_is_fallback) VALUES ({int(STORE)},'receipt fixture',0,TRUE)")
    c = C2(base, sql)
    shop = c.t
    results = {}

    def unchanged(tag, request):
        # Full checksums, not counts alone. Exclude ephemeral sessions, traffic and request IDs.
        # Confirm the engine actually returned checksums; comparing two absent values is not evidence.
        tables = ("consumption_order", "consumption_order_item", "order_settlement", "inventory_reservation",
                  "inventory_movement", "product_sku", "external_collection_evidence", "payment_record",
                  "payment_split", "refund_request", "refund_record", "refund_allocation", "wallet_ledger",
                  "coupon_redemption", "idempotency_record", "audit_log", "outbox_event", "settlement_receivable_fact")
        def digest():
            rows = [line.split("\t") for line in sql("CHECKSUM TABLE " + ",".join(tables) + " EXTENDED").splitlines()]
            check(len(rows) == len(tables) and all(len(r) == 2 and r[1].isascii() and r[1].isdigit() for r in rows)
                  and {r[0].split(".")[-1] for r in rows} == set(tables), "incomplete checksum coverage")
            return dict(rows)
        old = digest()
        answer = request()
        after = digest()
        changed = sorted(name.split(".")[-1] for name in old if after.get(name) != old[name])
        check(not changed, tag + ": changed table(s): " + ", ".join(changed))
        return answer

    # Current real C1 first-payment and C2 supplement via HTTP, including an actual
    # new disposable C2 voucher and controlled receivable fixture (not M4).
    order, batch = c.original("receipt-baseline")
    s = c.summary(order, batch)
    check(s["total_refundable_amount"] == "10.00", "C1 summary")
    ref, _ = c.receivable(order, batch, "receipt-control", verified="13.00")
    c2_anchor = int(c.receipt(order, batch, "receipt-control"))
    c.submit(order, batch, "receipt-control", c.body(order, batch, ref, str(c2_anchor)))
    check(c.summary(order, batch)["total_refundable_amount"] == "13.00", "C2 summary")
    c.refund(order, batch, "receipt-control", "cash", "2.00")
    s = c.summary(order, batch)
    check(s["total_refundable_amount"] == "11.00", "D refund summary")
    check(sql("SELECT COUNT(*) FROM payment_split WHERE store_id=" + STORE
              + " AND external_collection_id=" + str(c2_anchor)) == "1", "C2 positive not linked")
    results["legacy_c1_c2_d"] = {"c1_refundable": "10.00", "c2_added": "3.00", "d_refunded": "2.00",
                                 "remaining_refundable": "11.00", "linked_cash_c2_splits": 1}

    # A new, explicitly synthetic expired parent; neither a real order, nor a recovery fact.
    def new_expired(at):
        return int(sql(f"""INSERT INTO consumption_order(store_id,customer_id,order_type,order_status,
          source_channel,business_scenario,order_performance_staff_id,occurred_at,created_at)
          VALUES({STORE},{STORE},'product','expired','customer_miniapp','normal',{STORE},{literal(timestamp(at))},
          UTC_TIMESTAMP(3));SELECT LAST_INSERT_ID()"""))

    def anchor(method, amount, at, tag):
        return int(sql(f"""INSERT INTO external_collection_evidence(store_id,payment_method,reference_digest,
          verified_amount,occurred_at) VALUES ({STORE},{literal(method)},UNHEX(SHA2({literal('synthetic-'+tag)},256)),
          {literal(amount)},{literal(timestamp(at))});SELECT LAST_INSERT_ID()"""))

    def projection(parent, legs, head_clock):
        # Append only V001-shaped rows to the disposable fixture. Keep every old
        # ledger row immutable. No raw code used here is a candidate migration.
        total = f"{sum(Decimal(amount) for _, amount, _ in legs):.2f}"
        sql_clock = literal(timestamp(head_clock))
        tenders = []
        for n, (method, amount, evidence) in enumerate(legs, 1):
            tenders.append(f"({STORE},@s,@p,{STORE},{n},{literal(method)},{literal(amount)},{int(evidence)})")
        return tuple(map(int, sql(f"""
          START TRANSACTION;
          INSERT INTO consumption_order(store_id,customer_id,recovery_of_order_id,order_type,order_status,
            source_channel,business_scenario,order_performance_staff_id,occurred_at,created_at)
            VALUES({STORE},{STORE},{int(parent)},'product','completed','customer_miniapp','normal',
              {STORE},{sql_clock},UTC_TIMESTAMP(3)); SET @o=LAST_INSERT_ID();
          INSERT INTO order_settlement(store_id,order_id,settlement_scope,settlement_status,original_receivable_amount,
            final_receivable_amount,settled_at,created_at) VALUES({STORE},@o,'whole_order','paid',
              {literal(total)},{literal(total)},{sql_clock},UTC_TIMESTAMP(3)); SET @s=LAST_INSERT_ID();
          INSERT INTO payment_record(store_id,order_id,customer_id,settlement_id,record_kind,total_payment_amount,
            payment_occurred_at,payment_confirmed_at,payment_confirmed_by_staff_id)
            VALUES({STORE},@o,{STORE},@s,'initial_settlement',{literal(total)},{sql_clock},UTC_TIMESTAMP(3),{STORE});
          SET @p=LAST_INSERT_ID();
          INSERT INTO payment_split(store_id,settlement_id,payment_record_id,customer_id,split_slot,payment_method,
            payment_amount,external_collection_id) VALUES {','.join(tenders)};
          COMMIT; SELECT @o,@s;
        """).split("\t")))

    china = timezone(timedelta(hours=8))
    day2 = (datetime.now(china) - timedelta(days=5)).replace(hour=0, minute=0, second=0, microsecond=0)
    first = day2 - timedelta(milliseconds=1)
    second = day2 + timedelta(milliseconds=1)
    # Exercise a genuine synthetic precursor: create/confirm via HTTP, then move
    # only this new unpaid fixture's deadline so we need not wait a whole day.
    # Do not set its status. The existing production scanner must release it.
    stock_before = shop.stock(c.sku)
    fresh = shop.confirm(shop.product_request("receipt-expiry", c.sku, 1), "receipt-hold", 1)
    expired_order = int(order_id(fresh))
    check(shop.reservations(expired_order) == ["held"], "fixture lacks an actual hold")
    claimed_at = datetime.now(timezone.utc)
    claimed_at = claimed_at.replace(microsecond=claimed_at.microsecond//1000*1000)
    sql(f"""START TRANSACTION; SET @exp=TIMESTAMPADD(SECOND,-1,UTC_TIMESTAMP(3));
        UPDATE consumption_order SET order_hold_expires_at=@exp WHERE store_id={STORE}
          AND order_id={expired_order} AND order_status='open';
        UPDATE inventory_reservation SET expires_at=@exp WHERE store_id={STORE}
          AND order_id={expired_order} AND reservation_status='held'; COMMIT;""")
    eventually(lambda: shop.order_state(expired_order), lambda s: s == "expired",
               "dedicated fixture scanner did not expire original", timeout=50)
    current = shop.staff_order(str(expired_order))
    check(shop.reservations(expired_order) == ["released"] and shop.stock(c.sku) == stock_before and
          shop.funds(expired_order) == (0, 0), "released original or stock changed unexpectedly")
    check(sql(f"""SELECT COUNT(*) FROM audit_log WHERE store_id={STORE} AND
          action_key='product.expire' AND object_type='consumption_order' AND object_id='{expired_order}'""") == "1",
          "missing single system expiry audit")
    # This producer and the independent station notice worker commit separately.
    # Wait for the observed event (do not patch its state or ignore the Outbox table).
    eventually(lambda: sql(f"""SELECT COUNT(*) FROM outbox_event e JOIN in_app_message m
          ON m.outbox_event_id=e.outbox_event_id AND m.message_type=e.event_type
          WHERE e.store_id={STORE} AND e.subject_id='{expired_order}' AND e.event_type='product.expire'
          AND e.delivery_state='delivered'"""), lambda n: n == "1",
          "expiry notice did not finish independently", timeout=30)
    eventually(lambda: sql(f"""SELECT COUNT(*) FROM outbox_event WHERE store_id={STORE}
          AND event_type IN ('product.request','product.confirm','product.expire','payment.initial')
          AND delivery_state<>'delivered'"""), lambda n: n == "0",
          "previous product notifications have not drained", timeout=30)
    original_facts = shop.order_facts(expired_order)
    results["upstream_expiry"] = {"actual_http_confirm": True, "observed_status": "expired",
                                   "reservation": "released", "payment_heads": 0, "single_expiry_audit": True,
                                   "expiry_in_app_notice_completed_before_snapshot": True}

    closed = (404, "NOT_FOUND")
    # Handles exist in the document, but no app mapping is present at this baseline.
    # A 404 here is the routing result, not a test of staff authority or happy-path recovery.
    def closed_routes():
        evidence = {"payment_method":"cash", "verified_amount":"100.00", "occurred_at":iso(first),
                    "reference":"SYNTHETIC-ONLY-01"}
        recovery = {"order_amount_version":current["order_amount_version"], "verified_fact_ref":"synthetic-fixture",
                    "actual_sale_at":iso(claimed_at), "actual_handover_at":iso(claimed_at),
                    "payment_occurred_at":iso(claimed_at),
                    "payment_splits":[{"payment_method":"cash", "payment_amount":"10.00"}]}
        for op, path, label, body in (
                ("createExternalCollectionEvidence", "/staff/external-collection-evidence", "receipt-closed", evidence),
                ("recoverExpiredProductSale", f"/staff/product-orders/{expired_order}/recover-offline-sale", "recover-closed", recovery)):
            req = OPS[op]["requestBody"]["content"]["application/json"]["schema"]
            Draft202012Validator({"$schema": SPEC["jsonSchemaDialect"], "components": SPEC["components"], **req},
                                 format_checker=FormatChecker()).validate(body)
            shop.write(op, path, label, body, failure=closed)
        for path in ("/staff/external-collection-evidence", "/staff/external-collection-evidence/1"):
            shop.get("proposedOnly", path, failure=closed)
    unchanged("unregistered receipt operations", closed_routes)
    check(shop.order_facts(expired_order) == original_facts, "closed route changed real synthetic expiry")
    results["closed_http"] = {"frozen_posts": [404, 404], "schema_valid_requests": 2, "proposed_gets": [404, 404],
                              "unchanged_tables": 18}

    def by_day(when):
        date = when.astimezone(china).date().isoformat()
        return Decimal(shop.get("getStorePerformance", "/owner/performance?" +
                       urlencode({"date_from": date, "date_to": date}))["consumption_paid"])
    before = by_day(first), by_day(second)
    parent = new_expired(first)
    a = anchor("cash", "100.00", first, "alpha")
    b = anchor("wechat", "20.00", second, "bravo")
    recovered, recovered_batch = projection(parent, [("cash", "80.00", a), ("wechat", "20.00", b)], second)
    # Baseline must refuse an unproven anchored initial split in real refund summary.
    packet = unchanged("anchored initial not an admitted M4", lambda:
                       c.summary(str(recovered), str(recovered_batch), failure=(409, "STATE_CONFLICT")))
    check("data" not in packet, "D returned a financial projection for incomplete provenance")
    after = by_day(first), by_day(second)
    observed = tuple(x-y for x, y in zip(after, before))
    check(observed == (Decimal("0.00"), Decimal("100.00")), "rebaseline: old reporting changed")
    results["pre_m4_read_boundaries"] = {"refund_summary_status": 409,
        "cash_and_wechat_independent_expected": ["80.00", "20.00"],
        "current_performance_delta_by_beijing_day": [str(x) for x in observed], "unchanged_tables": 18}

    # A distinct newly appended order incorrectly re-using C2's original anchor
    # makes the old control receipt ambiguous, even if no historical record was edited.
    # This is a counterexample that the candidate's admission policy must prohibit.
    parent2 = new_expired(first)
    projection(parent2, [("cash", "1.00", c2_anchor)], c.voucher_at)
    packet = unchanged("C2 anchor reuse must not relax legacy D", lambda:
                       c.summary(order, batch, failure=(409, "STATE_CONFLICT")))
    check("data" not in packet, "C2 ambiguity became a successful balance")
    check(sql(f"SELECT COUNT(*) FROM payment_split WHERE store_id={STORE} AND external_collection_id={c2_anchor}")
          == "2", "cross-case control not installed")
    results["legacy_c2_collision"] = {"legacy_d_summary_before_reuse": 200,
                                       "legacy_d_summary_after_reuse": 409, "unchanged_tables": 18}
    print("PASS receipt boundary: baseline C1/C2/D; 4 closed HTTP entries; cross-day projection; legacy C2 collision.")
    return {"verdict": "PASS", **results}


def check_launcher(env, socket_uri):
    """Only a new fixture under the local Docker engine; reject overrides, don't log their values."""
    denied = {"DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "JDK_JAVA_OPTIONS", "JAVA_TOOL_OPTIONS",
              "_JAVA_OPTIONS", "JDK_JAVAC_OPTIONS"}
    prefixes = ("SPRING_", "NEWPET_", "MYSQL_", "COMPOSE_", "MANAGEMENT_", "SERVER_")
    if any(k.upper() in denied or k.upper().startswith(prefixes) for k in env):
        raise ValueError("clear inherited service or JVM overrides before running the disposable fixture")
    uri = socket_uri.strip().lower()
    if not (uri.startswith("unix:///") or uri.startswith("npipe:////./pipe/")):
        raise ValueError("a local Docker socket or local Windows pipe is required")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("run without -O: repository contract checks require assertions")
    if not {"-h", "--help"}.intersection(sys.argv[1:]):
        # 'context inspect' reads local Docker CLI metadata; no call to a remote daemon.
        try:
            uri = subprocess.check_output(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                                          timeout=10, text=True)
            check_launcher(os.environ, uri)
        except (OSError, ValueError, subprocess.SubprocessError) as failure:
            raise SystemExit("isolated local Docker preflight failed; no fixture started") from failure
        install_opener(build_opener(ProxyHandler({})))
    main(exercise, None, server_env=LOCAL)
