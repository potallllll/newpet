"""E2's two-read frozen contract fence; use final tree or its local worktree before packaging."""
import argparse
from copy import deepcopy
import csv
import io
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BASE = "7cc8bc64206adf6512cc77bd9cc217c549dba04d"
SPEC, TRACE = "contracts/openapi.batch-a.json", "contracts/field-trace.csv"
READS = {"/staff/orders": "listStaffOrders", "/staff/orders/{order_id}": "getStaffOrder"}
DEFINITION = {"anyOf": [{"type": "string", "enum": ["normal", "boarding_feed"]}, {"type": "null"}],
              "readOnly": True}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def artifact(rev, path):
    return (ROOT / path).read_bytes() if rev == "WORKTREE" else git("show", rev + ":" + path)


def check(rev):
    from jsonschema import Draft202012Validator

    scope = ["contracts/", "backend/src/main/resources/db/migration/", "docs/"]
    refs = [BASE] if rev == "WORKTREE" else [BASE + ".." + rev]
    paths = set(git("diff", "--name-only", "--no-renames", *refs, "--", *scope).decode().splitlines())
    if rev == "WORKTREE":
        paths.update(git("ls-files", "--others", "--exclude-standard", "--", *scope).decode().splitlines())
    assert paths == {SPEC, TRACE}, paths
    old, new = [json.loads(artifact(r, SPEC)) for r in (BASE, rev)]
    expected = deepcopy(old["components"]["schemas"]["StaffOrder"])
    expected["properties"]["business_scenario"] = DEFINITION
    expected["required"].append("business_scenario")
    schemas = new["components"]["schemas"]
    assert schemas["StaffOrderRead"] == expected
    assert schemas["StaffOrderList"]["properties"]["items"]["items"]["$ref"] == "#/components/schemas/StaffOrderRead"
    consumers = {"StaffOrderList": [], "StaffOrderRead": []}

    def references(o, name):
        if isinstance(o, dict):
            return o.get("$ref") == "#/components/schemas/" + name or any(references(y, name) for y in o.values())
        if isinstance(o, list):
            return any(references(y, name) for y in o)
        return False

    for methods in new["paths"].values():
        for op in methods.values():
            if isinstance(op, dict) and "operationId" in op:
                for name in consumers:
                    if references(op.get("responses", {}), name):
                        consumers[name].append(op["operationId"])
    assert consumers == {"StaffOrderList": ["listStaffOrders"], "StaffOrderRead": ["getStaffOrder"]}
    observed = set()
    for path in READS:
        op = new["paths"][path]["get"]
        assert op["operationId"] == READS[path]
        response = op["responses"]["200"]["content"]["application/json"]
        validator = Draft202012Validator({**response["schema"], "components": new["components"]})
        examples = response.pop("examples")
        for e in examples.values():
            value = e["value"]
            validator.validate(value)
            for order in (value["data"]["items"] if path == "/staff/orders" else [value["data"]]):
                observed.add((order["order"]["order_type"], order["business_scenario"]))
        if path.endswith("{order_id}"):
            schema = response["schema"]["properties"]["data"]
            assert schema == {"$ref": "#/components/schemas/StaffOrderRead"}
            schema["$ref"] = "#/components/schemas/StaffOrder"
    assert observed == {("product", "normal"), ("product", "boarding_feed"), ("boarding", None)}
    schemas.pop("StaffOrderRead")
    schemas["StaffOrderList"]["properties"]["items"]["items"]["$ref"] = "#/components/schemas/StaffOrder"
    assert new == old, "unapproved OpenAPI delta"

    def lines(r):
        content = artifact(r, TRACE).decode("utf-8")
        data = list(csv.DictReader(io.StringIO(content)))
        by_name = {row["api_property"]: row for row in data}
        assert len(by_name) == len(data)
        return by_name
    before, after = lines(BASE), lines(rev)
    assert set(after) == set(before) | {"business_scenario"}
    row = after.pop("business_scenario")
    assert (row["registered_field_ids"], row["status"], row["mapping_class"], row["schemas"]) == (
        "F-ORD-028", "C", "registry", "StaffOrderRead")
    for name in old["components"]["schemas"]["StaffOrder"]["properties"]:
        names = after[name]["schemas"].split(" | ")
        assert names.count("StaffOrderRead") == 1
        names.remove("StaffOrderRead")
        after[name]["schemas"] = " | ".join(names)
    assert after == before, "unapproved field trace delta"
    print("PASS E2 scope: two authorized staff GETs, closed StaffOrderRead, three examples, ten trace rows; "
          "customer/shared mutations, auth matrix, migrations, registry and docs unchanged.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("head", nargs="?", default="WORKTREE")
    check(parser.parse_args().head)
