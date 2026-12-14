"""Offline rollback dry-run for the M5.2 synthetic, append-only cash-order fixture.
Reads a small JSON document on stdin. No service clients, file writes, commands, or executable rollback.
Matching observations checks internal consistency, not authenticity, target approval, or readiness to reconnect.
"""
import argparse
import copy
import hashlib
import json
import re
import sys

KIND = "newpet-m52-synthetic-v1"
ISOLATION = {"mysql_tcp_endpoints": 0, "app_connections": 0, "workers_started": 0, "external_channels": 0}
FENCES = {"writes": "frozen", "workers": "frozen", "outbound": "frozen", "rollback_db": "read_only"}
STAGES = ("source_cut", "restored_cut", "source_freeze", "rollback_before", "rollback_after")
METRICS = ("paid_cents", "split_cents", "refund_cents", "allocation_cents", "net_cents",
           "on_hand", "reserved", "audits", "linked_refund_legs", "refund_legs")

def require(condition, error):
    if not condition:
        raise ValueError(error)

def fields(obj, names, where):
    require(type(obj) is dict and set(obj) == set(names), "unexpected or missing fields: " + where)

def digest(value, size, where):
    require(type(value) is str and re.fullmatch("[0-9a-f]{"+str(size)+"}", value), "invalid digest: " + where)

def natural(value):
    return type(value) is int and value >= 0  # JSON true is not a count

def check(plan, before_switch=False):
    fields(plan, ("kind","roles","restore_initial_user_schemas","isolation","fences","artifacts","snapshots","post_cut_order"), "plan")
    require(plan["kind"] == KIND, "synthetic input only")
    roles = plan["roles"]
    fields(roles, ("source","pitr","rollback"), "roles")
    for name, value in roles.items():
        digest(value, 64, "role "+name)
    require(len(set(roles.values())) == 3, "source, historical destination and full-ledger rollback copy must differ")
    require(type(plan["restore_initial_user_schemas"]) is int and plan["restore_initial_user_schemas"] == 0,
            "historical destination not demonstrated empty before restore")
    fields(plan["isolation"], ISOLATION, "isolation")
    require(all(type(x) is int and x == 0 for x in plan["isolation"].values()), "environment is not closed")
    require(plan["fences"] == FENCES, "no switch under missing write, worker, outbound, or database fence")

    snapshots = plan["snapshots"]
    fields(snapshots, STAGES[:-1] if before_switch else STAGES, "snapshots")
    for name, s in snapshots.items():
        fields(s, ("ddl_sha256","tables_sha256","orders",*METRICS), name)
        for k in ("ddl_sha256", "tables_sha256"):
            digest(s[k], 64, name+"."+k)
        ids = s["orders"]
        require(type(ids) is list and ids and all(natural(x) and x > 0 for x in ids) and ids == sorted(set(ids)),
                "need sorted and unique synthetic order keys")
        require(all(natural(s[k]) for k in METRICS), "counts and money must be nonnegative integers in this fixture")
        require(s["paid_cents"] == s["split_cents"] and s["refund_cents"] == s["allocation_cents"]
                and s["net_cents"] == s["paid_cents"] - s["refund_cents"], "cash head, leg, or net mismatch")
        require(s["refund_legs"] == s["linked_refund_legs"] and (s["refund_legs"] > 0) == (s["refund_cents"] > 0),
                "cash refund not reconciled to original split")
        require(s["reserved"] <= s["on_hand"] and s["audits"] >= len(ids), "stock or audit count mismatch")
    cut, restored, frozen, before = (snapshots[x] for x in STAGES[:-1])
    require(cut == restored, "PITR must equal source at the selected commit")
    require(frozen == before, "rollback target is not the entire frozen ledger")
    if not before_switch:
        require(before == snapshots["rollback_after"], "application rollback must preserve the ENTIRE frozen ledger")
    marker = plan["post_cut_order"]
    require(natural(marker) and marker > 0 and marker not in cut["orders"] and marker in frozen["orders"]
            and set(cut["orders"]) <= set(frozen["orders"]) and cut["tables_sha256"] != frozen["tables_sha256"],
            "late same-time order missing, historical copy reused, or original order lost")
    schema = cut["ddl_sha256"]
    require(all(s["ddl_sha256"] == schema for s in snapshots.values()), "do not roll back a migration")
    artifacts = plan["artifacts"]
    fields(artifacts, ("candidate","previous"), "artifact pairs")
    for name, value in artifacts.items():
        fields(value, ("revision","app","worker","reads_schema"), name)
        digest(value["revision"], 40, name+".revision")
        for k in ("app","worker","reads_schema"):
            digest(value[k], 64, name+"."+k)
        require(value["reads_schema"] == schema, "declared reader schema is incompatible")
    a,b = artifacts["candidate"], artifacts["previous"]
    require(a["revision"] != b["revision"] and (a["app"],a["worker"]) != (b["app"],b["worker"]),
            "need a distinct nominated application/worker pair")
    return {"result":"PLAN_ONLY" if before_switch else "OFFLINE_CHECK_ONLY",
            "environment":"synthetic", "reconnect":"HOLD", "release":"HOLD", "performed_actions":[],
            "post_cut_order_retained":marker, "post_observation_required":before_switch,
            "nominated_previous":dict(b), "proposed_sequence":[
                "retain_ingress_writes_workers_and_outbound_fences",
                "keep_full_frozen_ledger_and_all_migrations",
                "select_nominated_app_and_worker_pair_only_if_separately_authorized",
                "compare_complete_row_digests_original_links_and_post_cut_order",
                "retain_fences_and_hold_reconnect_regardless_of_offline_result"]}

def example():
    def h(x): return hashlib.sha256(x.encode("ascii")).hexdigest()
    schema = h("schema fixture only")
    def snapshot(n):
        paid = (15000,17500)[n]; qty = (38,36)[n]
        return {"ddl_sha256":schema,"tables_sha256":h("fixture ledger "+str(n)),"orders":[101,102,103][:2+n],
                "paid_cents":paid,"split_cents":paid,"refund_cents":3000,"allocation_cents":3000,"net_cents":paid-3000,
                "on_hand":qty,"reserved":0,"audits":3+n,"linked_refund_legs":1,"refund_legs":1}
    return {"kind":KIND,"roles":{k:h(k) for k in ("source","pitr","rollback")},"restore_initial_user_schemas":0,
            "isolation":dict(ISOLATION),"fences":dict(FENCES),"artifacts":{k:{"revision":h("sim "+k)[:40],"app":h("app "+k),
            "worker":h("worker "+k),"reads_schema":schema} for k in ("candidate","previous")},
            "snapshots":{k:snapshot(int(i >= 2)) for i,k in enumerate(STAGES)},"post_cut_order":103}

def unique(pairs):
    out = {}
    for k,v in pairs:
        require(k not in out, "duplicate JSON key")
        out[k] = v
    return out

def decode(raw):
    require(len(raw) <= 256*1024, "oversized input")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)

def self_test():
    e = example()
    ref = copy.deepcopy(e)
    require(check(e)["performed_actions"] == [] and e == ref, "positive control or input immutability failed")
    pre = copy.deepcopy(e); del pre["snapshots"]["rollback_after"]
    require(check(pre, True)["post_observation_required"], "pre-switch dry run must require independent later readback")
    for obj, phase in ((pre, False), (e, True)):
        try: check(obj, phase)
        except ValueError: continue
        raise AssertionError("required phase boundary was not enforced")
    tests = []
    def case(path,value):
        x = copy.deepcopy(e)
        p = x
        path = path.split(".")
        for key in path[:-1]: p = p[key]
        p[path[-1]] = value
        tests.append(x)
    case("kind", "production"); case("roles.pitr", e["roles"]["source"]); case("roles.rollback",e["roles"]["pitr"])
    case("restore_initial_user_schemas",1); case("restore_initial_user_schemas",False)
    for k in ISOLATION: case("isolation."+k, 1)
    for k in FENCES: case("fences."+k,"open")
    case("isolation.workers_started",False)
    case("artifacts.previous",e["artifacts"]["candidate"]); case("artifacts.previous.worker","")
    case("artifacts.previous.reads_schema","a"*64); case("artifacts.previous.revision","main")
    case("post_cut_order",101); case("post_cut_order",999)
    case("snapshots.rollback_before",e["snapshots"]["restored_cut"])
    case("snapshots.rollback_after.tables_sha256","a"*64)  # same totals, altered row / original order linkage
    case("snapshots.restored_cut.net_cents",12001); case("snapshots.source_cut.paid_cents",True)
    case("snapshots.source_cut.linked_refund_legs",0); case("snapshots.source_cut.refund_legs",0)
    case("snapshots.source_cut.reserved",39); case("snapshots.source_cut.audits",0)
    case("snapshots.restored_cut.orders",[101,101]); case("snapshots.restored_cut.orders",[102,101])
    case("snapshots.rollback_after.ddl_sha256","b"*64); case("snapshots.source_freeze.split_cents",17499)
    for k in ("rollback_after","source_freeze"):
        x = copy.deepcopy(e); del x["snapshots"][k]; tests.append(x)
    for x in tests:
        try: check(x)
        except ValueError: continue
        raise AssertionError("unsafe synthetic manifest accepted")
    malformed = [b'{"kind":1,"kind":2}', b'not json', b" "*(256*1024+1)]
    for raw in malformed:
        try: decode(raw)
        except ValueError: continue
        raise AssertionError("unsafe input accepted")
    return {"synthetic_positive_controls":2,"rejected_controls":len(tests)+len(malformed)+2,"reconnect":"HOLD"}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for k in ("--prepare", "--check", "--example", "--self-test"):
        mode.add_argument(k, action="store_true")
    args = parser.parse_args()
    try:
        out = self_test() if args.self_test else example() if args.example else check(decode(sys.stdin.buffer.read(256*1024+1)), args.prepare)
        print(json.dumps(out, ensure_ascii=True, sort_keys=True, indent=2))
    except (ValueError, RecursionError) as error:
        print("HOLD: "+str(error), file=sys.stderr)
        sys.exit(2)
