"""Only the approved E1 transport addition may change any frozen file in the introducing PR."""
import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "79fae91d659552b98dbcba4ca14ff8be5f302224"
SPEC = "contracts/openapi.batch-a.json"
OP = "/staff/orders/{order_id}/performance-attribution"
PROPERTY = "x-miniapp-transport"
TRANSPORT = {"method": "POST", "header": "X-HTTP-Method-Override", "value": "PATCH"}
GOVERNED = ["contracts/", "backend/src/main/resources/db/migration/", "docs/FIELD-REGISTRY.md"]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def check(base, head):
    local = head == "WORKTREE"
    for rev in [base] if local else [base, head]:
        assert re.fullmatch(r"[a-f0-9]{40}", rev) and git("rev-parse", "--verify", rev + "^{commit}").decode().strip() == rev
    old_bytes = git("show", base + ":" + SPEC)
    new_bytes = (ROOT / SPEC).read_bytes() if local else git("show", head + ":" + SPEC)
    old, new = json.loads(old_bytes), json.loads(new_bytes)
    previous = old["paths"][OP]["patch"]
    current = new["paths"][OP]["patch"]
    assert current["operationId"] == previous["operationId"] == "changeOrderAttribution"
    assert current.get(PROPERTY) == TRANSPORT, "canonical E1 transport is missing or malformed"
    if PROPERTY in previous:
        assert previous[PROPERTY] == TRANSPORT
        print("E1 already in base; its approved transport is intact. No E2 approval implied.")
        return
    assert base == BASELINE, "E1 introduction baseline changed; review before porting"
    diff = [base] if local else [base + ".." + head]
    paths = set(git("diff", "--name-only", "--no-renames", *diff, "--", *GOVERNED).decode().splitlines())
    if local:
        paths.update(git("ls-files", "--others", "--exclude-standard", "--", *GOVERNED).decode().splitlines())
    assert paths == {SPEC}, ("unexpected frozen delta", sorted(paths))
    current.pop(PROPERTY)
    assert old == new, "E1 changed something beyond its single transport declaration"
    # Compare raw bytes too, so a format-only rewrite or unrelated whitespace cannot sneak in.
    summary = ('        "summary": ' + json.dumps(previous["summary"], ensure_ascii=False) + ',\n').encode()
    addition = ('        "x-miniapp-transport": {\n'
                '          "method": "POST",\n          "header": "X-HTTP-Method-Override",\n'
                '          "value": "PATCH"\n        },\n').encode()
    assert old_bytes.count(summary) == 1 and new_bytes == old_bytes.replace(summary, summary + addition)
    print("E1 frozen scope passed: 1 transport property; all other contracts, migrations and field registry byte-identical.")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("base")
    args.add_argument("head")
    ns = args.parse_args()
    check(ns.base, ns.head)
