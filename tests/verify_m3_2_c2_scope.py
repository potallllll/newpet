"""C2 introduction allowlist and durable frozen contract/migration guard."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BASE = "36e69f1efddd5fb86b4cb390fb61c6d75a29c425"
MIGRATIONS = "backend/src/main/resources/db/migration/"
NEW = MIGRATIONS + "V003__settlement_receivable_fact.sql"
V003_SHA256 = "ddc82c65989e4983d061cebc02d04892a643d118a9798ebe9fb627b322b9054f"
FROZEN = ("contracts/", MIGRATIONS)

# M4.2 consumption-history read contract: the four reviewed Git blob
# post-images (local reviewed a09c310), not a directory or file-name waiver.
M42_CONTRACT_SHA256 = {
    "contracts/openapi.batch-a.json": "0bb2d568a555ef983027ec791a8a8e8a798428293d9d4b546fd9105f03f3e2ea",
    "contracts/authorization-matrix.csv": "395d5b7840d9cdecf068500546fab8a8a7a0eecf092665ca7b106265a0d77e63",
    "contracts/field-trace.csv": "141c832e9af494b8e46992862758ee2a14ee2a0bd4a8284ca344d231f46001e6",
    "contracts/parameter-trace.csv": "a0e1cc10b2050c64bec7ab4659afad8c2a1a8ac981be985381e13fed7f76fee4",
}
C2_FROZEN = {NEW: "A"}
M42_FROZEN = C2_FROZEN | dict.fromkeys(M42_CONTRACT_SHA256, "M")
C2_STATE, M42_STATE, UNIFIED_STATE, OPENID_STATE = 0, 1, 2, 3
# Only the exact approved architecture delta; earlier migrations and earlier states stay frozen.
UNIFIED_FROZEN = M42_FROZEN | {MIGRATIONS+"V004__unified_wechat_issuer.sql": "A"}
UNIFIED_POSTIMAGES = {
    "contracts/openapi.batch-a.json": "9a2edcc85b282098bc1f07432c1e4491341909704b9d74854044561a9fa33995",
    "contracts/authorization-matrix.csv": "c7ca1d4fef3184a746f94854fe8d389fbac602ce253bf41e0470e5a0553c2900",
    "contracts/field-trace.csv": "7e798fcee463f5d0aeb9bb9206e987c39910f6ad65943ebf12bfa8ee9b92a290",
    "contracts/parameter-trace.csv": "a0e1cc10b2050c64bec7ab4659afad8c2a1a8ac981be985381e13fed7f76fee4",
    "backend/src/main/resources/db/migration/V004__unified_wechat_issuer.sql": "602b865858bb7ffd83e2c64498281fd646c9db586e2aa9766b7cc96b99a7ebb0"
}

# The authorized OpenID-first stage is one additive migration and three updated
# contract blobs. Pin the whole resulting set; never relax earlier historical states.
OPENID_MIGRATION = MIGRATIONS + "V005__restricted_wechat_identity_session.sql"
OPENID_FROZEN = UNIFIED_FROZEN | {OPENID_MIGRATION: "A"}
OPENID_POSTIMAGES = UNIFIED_POSTIMAGES | {
    "contracts/openapi.batch-a.json": "1299356b968ce85a52c34f87ab23488d163f46228bf0ea0dfd7821dec7bf5751",
    "contracts/authorization-matrix.csv": "3b59f08fdfd4853c1ccca82140cf3db981436e0dfc1f790d04bf43a9401a09b2",
    "contracts/field-trace.csv": "43af33a5a8642566fd316246fcc5cb16241d60ed24dead528e61d507849a0379",
    OPENID_MIGRATION: "1d2850af536d29c65f80a9804e2587c68ad1b134e92e284004e8b9a179c01aff",
}

# Account result-view projection in 15a3553; previously only tracked by verify_unified_scope.py.
VIEWED_STATE, MANUAL_STATE = 4, 5
VIEWED_POSTIMAGES = OPENID_POSTIMAGES | {
    "contracts/openapi.batch-a.json":"fdf1399f77d46650547a5b5528d54bf5e7952de2ec00238831135a5fed92fce5",
    "contracts/field-trace.csv":"317dde0d2fad5fdd322e5aec2b87e2bd1649747d8d12fda522c06190be9604f3",
}
MANUAL_FROZEN = OPENID_FROZEN | {"backend/src/main/resources/db/migration/V006__customer_self_reported_mobile.sql":"A"}
MANUAL_POSTIMAGES = VIEWED_POSTIMAGES | {
    "contracts/openapi.batch-a.json": "2a5b646a660b115a20f3734622fa654ed992df17f2ff76fc689d4ef1892d9917",
    "contracts/authorization-matrix.csv": "5d254311ff5198f7491cac0e30f05366438ccf11fefb171f08fbcc75a4581546",
    "contracts/field-trace.csv": "2f54887c3e50132d19fe0217f3e984e61b99319bd64bc0a5ee22b3f25cfd0371",
    "backend/src/main/resources/db/migration/V006__customer_self_reported_mobile.sql": "1ee0f722754b56cc3256f58d6ddb5f5cbc83a1aa96065eb26497e751a49b054e"
}

GEO_STATE = 6
GEO_FROZEN = MANUAL_FROZEN | {MIGRATIONS+"V007__verified_store_coordinates.sql":"A"}
GEO_POSTIMAGES = MANUAL_POSTIMAGES | {
    "contracts/openapi.batch-a.json":"f38a544f78ba4765d89d98a94277fd6496ecdd9f7af0f822cfe6484005742a0e",
    "contracts/field-trace.csv":"9fecd9b4c0ea944ed7b2b5f921ed8d555afa85a6f0f25d7f8e327d223ae47ad1",
    "backend/src/main/resources/db/migration/V007__verified_store_coordinates.sql":"ab5af2467a8400745f215ea66fc901e03a241ad955a9b365c0bec7761b14c96b",
}

# R69 2026-12-30 user-authorized narrow operating identity policy. V001–V007 bytes unchanged.
R69_STATE = 7
R69_POSTIMAGES = GEO_POSTIMAGES | {
    "contracts/openapi.batch-a.json": "11e050a0e17b4fd52f0733a05dc1408bade0f26c4687abcefbff66c56570d893",
    "contracts/authorization-matrix.csv": "8a4a4265799494c0781e38a8ca019cd447b0132ae05cb7296f2fbaf21cf782fc",
    "contracts/field-trace.csv": "07149a54d4d1c1be4c7444b9b4b6b2e02e07d4faad8d44411d46efd528069ced",
}

# Approved v0.2 paths plus v0.3's one workflow edit; no docs/contract change.
ADDED = {
    "apps/staff-miniapp/src/pages/index/LocalSupplement.vue",
    "apps/staff-miniapp/src/pages/index/local-supplement.ts",
    "backend/src/main/java/com/newpet/order/RefundPaymentFacts.java",
    "backend/src/main/java/com/newpet/order/SupplementalPayments.java",
    "backend/src/main/java/com/newpet/order/SupplementalProof.java",
    "backend/src/main/java/com/newpet/web/SupplementalPaymentsController.java",
    NEW,
    "tests/c2_fixture.py",
    "tests/verify_m3_2_c2.py",
    "tests/verify_m3_2_c2_clients.cjs",
    "tests/verify_m3_2_c2_migration.py",
    "tests/verify_m3_2_c2_scope.py",
}
MODIFIED = {
    ".github/workflows/ci.yml",
    "apps/shared/k2.ts",
    "apps/staff-miniapp/src/pages/index/index.vue",
    "backend/src/main/java/com/newpet/order/ConsumptionRefunds.java",
    "backend/src/main/java/com/newpet/order/RefundSummaries.java",
}
APPROVED = {path: "A" for path in ADDED} | {path: "M" for path in MODIFIED}


def require(valid, message):
    # Unlike assert, remain active if Python is invoked with -O.
    if not valid:
        raise SystemExit(f"C2 scope failed: {message}")


def git(*args):
    checked = subprocess.run(["git", *args], cwd=ROOT, capture_output=True)
    require(checked.returncode == 0, checked.stderr.decode(errors="replace").strip()
            or f"Git command {args[0]} failed")
    return checked.stdout


def commit(revision):
    require(re.fullmatch(r"[a-f0-9]{40}", revision) and revision != "0" * 40,
            "a complete, nonzero lowercase commit SHA is required")
    require(git("rev-parse", "--verify", revision + "^{commit}").decode().strip() == revision,
            f"{revision} is not an exact commit")
    return revision


def changes(revision, paths=()):
    local = revision == "WORKTREE"
    refs = (BASE,) if local else (BASE, revision)
    fields = git("diff", "--name-status", "--no-renames", "-z", *refs, "--", *paths).decode().split("\0")
    require(fields[-1] == "" and len(fields) % 2 == 1, "malformed Git path diff")
    result = {file: status for status, file in zip(fields[0:-1:2], fields[1::2])}
    if local:
        new = git("ls-files", "--others", "--exclude-standard", "-z", "--", *paths).decode().split("\0")
        result.update({file: "A" for file in new if file})
    return result


def guarded_bytes(revision, filename):
    if revision == "WORKTREE":
        file = ROOT / filename
        require(file.is_file() and not file.is_symlink() and not file.stat().st_mode & 0o111,
                f"{filename} must be an ordinary nonexecutable file")
        raw = file.read_bytes()
    else:
        entry = git("ls-tree", revision, "--", filename).decode().split("\t", 1)[0].split()
        require(entry[:2] == ["100644", "blob"], f"{filename} must be an ordinary nonexecutable file")
        raw = git("show", revision + ":" + filename)
    return raw


def approved_bytes(revision, filename, sha256):
    raw = guarded_bytes(revision, filename)
    require(hashlib.sha256(raw).hexdigest() == sha256, f"approved {filename} bytes changed")
    return raw


def check_frozen(revision):
    frozen_changes = changes(revision, FROZEN)
    is_m42 = frozen_changes == M42_FROZEN
    unified = frozen_changes == UNIFIED_FROZEN
    openid = frozen_changes == OPENID_FROZEN
    manual = frozen_changes == MANUAL_FROZEN
    geo = frozen_changes == GEO_FROZEN
    require(geo or manual or openid or unified or is_m42 or frozen_changes == C2_FROZEN,
            f"{revision}: unauthorized contracts/ or migration scope: {frozen_changes}")
    viewed = False
    r69 = False
    if geo:
        name="contracts/openapi.batch-a.json"
        data=(ROOT/name).read_bytes() if revision=="WORKTREE" else git("show",revision+":"+name)
        r69=hashlib.sha256(data).hexdigest()==R69_POSTIMAGES[name]
        for filename,digest in (R69_POSTIMAGES if r69 else GEO_POSTIMAGES).items(): approved_bytes(revision,filename,digest)
    elif manual:
        for filename,digest in MANUAL_POSTIMAGES.items(): approved_bytes(revision,filename,digest)
    elif openid:
        name="contracts/openapi.batch-a.json"
        data=guarded_bytes(revision,name)
        viewed=hashlib.sha256(data).hexdigest()==VIEWED_POSTIMAGES[name]
        for filename,digest in (VIEWED_POSTIMAGES if viewed else OPENID_POSTIMAGES).items(): approved_bytes(revision,filename,digest)
    elif unified:
        for filename, digest in UNIFIED_POSTIMAGES.items(): approved_bytes(revision,filename,digest)
    elif is_m42:
        for filename, sha256 in M42_CONTRACT_SHA256.items():
            approved_bytes(revision, filename, sha256)
    raw = approved_bytes(revision, NEW, V003_SHA256)
    ddl = "\n".join(line for line in raw.decode("utf-8").splitlines() if not line.lstrip().startswith("--"))
    require(re.fullmatch(r"\s*CREATE TABLE settlement_receivable_fact\s*\(.*\)\s*ENGINE=InnoDB[^;]*;\s*", ddl, re.S)
            and ddl.count(";") == 1
            and not re.search(r"\b(?:ALTER|DROP|INSERT|UPDATE|DELETE|REPLACE|TRUNCATE)\b", ddl, re.I),
            "V003 must add exactly one table, never rewrite data")
    return R69_STATE if r69 else GEO_STATE if geo else MANUAL_STATE if manual else VIEWED_STATE if viewed else OPENID_STATE if openid else UNIFIED_STATE if unified else M42_STATE if is_m42 else C2_STATE


def advance_frozen(revision, previous):
    current = check_frozen(revision)
    require(current != R69_STATE or previous >= GEO_STATE, f"{revision}: R69 operating identity requires reviewed V007 baseline")
    require(current != GEO_STATE or previous >= MANUAL_STATE, f"{revision}: geo stage requires reviewed V006 phone baseline")
    require(current != MANUAL_STATE or previous >= VIEWED_STATE, f"{revision}: manual registration requires the reviewed V005 and UI baseline")
    require(current != VIEWED_STATE or previous >= OPENID_STATE, f"{revision}: R64 read-only projection requires the OpenID-first baseline")
    require(current != OPENID_STATE or previous >= UNIFIED_STATE, f"{revision}: OpenID-first requires the unified issuer baseline")
    require(current >= previous, f"{revision}: the approved M4.2 contract cannot be reverted")
    return current


def exact_introduction(revision):
    seen = changes(revision)
    require(seen == APPROVED, "introduction is not exactly the 17 approved M/A paths; "
            f"missing/wrong={sorted(APPROVED.items() - seen.items())}; "
            f"unexpected/wrong={sorted(seen.items() - APPROVED.items())}")
    require(check_frozen(revision) == C2_STATE, "C2 introduction cannot introduce the M4.2 contract")


def first_parent_history(revision):
    history = git("rev-list", "--first-parent", revision).decode().splitlines()
    require(BASE in history, f"{revision}: approved baseline is not in the first-parent history")
    return history[:history.index(BASE)]


def approved_history(main_before):
    # Require the exact original C2 introduction and validate the states on
    # the mainline since it, rather than trusting the latest diff alone.
    chronological = list(reversed(first_parent_history(main_before)))
    for index, revision in enumerate(chronological):
        if changes(revision) == APPROVED:
            exact_introduction(revision)
            state = C2_STATE
            for later in chronological[index + 1:]:
                state = advance_frozen(later, state)
            return revision, state
    require(False, "mainline contains no exact approved C2 introduction")


def verify(revision="WORKTREE"):
    commit(BASE)
    if revision == "WORKTREE":
        parent = git("rev-parse", "HEAD").decode().strip()
        if parent != BASE:
            introduction, previous = approved_history(commit(parent))
            advance_frozen(revision, previous)
            print(f"PASS C2 continuing frozen scope (introduced at {introduction}).")
            return
    else:
        revision = commit(revision)
        require(git("merge-base", BASE, revision).decode().strip() == BASE,
                "candidate does not descend from the approved baseline")
    exact_introduction(revision)
    print("PASS C2 exact scope: 17 approved paths; contracts/docs/V001/V002 unchanged; one pinned V003 table.")


def verify_event(event, before, head, tested):
    require(git("rev-parse", "--is-shallow-repository").strip() == b"false",
            "CI requires full Git history (checkout fetch-depth: 0)")
    commit(BASE)
    before, head, tested = map(commit, (before, head, tested))
    require(git("rev-parse", "HEAD").decode().strip() == tested,
            "the checked-out commit is not the tested SHA")
    require(git("merge-base", BASE, head).decode().strip() == BASE,
            "candidate does not descend from the approved baseline")
    if event == "pull_request":
        parents = git("show", "-s", "--format=%P", tested).decode().split()
        require(parents == [before, head], "tested PR checkout is not the merge of the declared base and head")
    else:
        require(head == tested, "push/dispatch must test the exact declared head")
        mainline = first_parent_history(head)
        require(before == BASE or before in mainline[1:],
                "push/dispatch pre-state is not an ancestor in the tested mainline")
        if event == "workflow_dispatch":
            require(git("rev-parse", tested + "^1").decode().strip() == before,
                    "dispatch pre-state must be the tested commit's first parent")
    if before == BASE:
        exact_introduction(head)
        exact_introduction(tested)
        require(git("rev-parse", head + "^{tree}") == git("rev-parse", tested + "^{tree}"),
                "introducing candidate and actually tested tree differ")
        print(f"PASS C2 {event}: exact introducing base/HEAD/tested trees and 17-path allowlist.")
    else:
        introduction, before_state = approved_history(before)
        if event == "pull_request":
            # A PR may have forked before the M4.2 contract reached main.
            # The source tip must preserve its own approved ancestor state;
            # the tested merge must preserve both sides' approved state.
            fork = commit(git("merge-base", before, head).decode().strip())
            fork_state = C2_STATE if fork == BASE else check_frozen(fork)
            head_state = advance_frozen(head, fork_state)
            require(check_frozen(tested) == max(before_state, head_state),
                    "tested merge did not preserve the approved frozen state of its declared parents")
        else:
            # Inspect every new first-parent commit in a multi-commit push;
            # an unauthorized intermediate tree is not repaired by a later tip.
            state = before_state
            for revision in reversed(mainline[:mainline.index(before)]):
                state = advance_frozen(revision, state)
        print(f"PASS C2 {event}: approved introduction {introduction}; all later frozen paths intact.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("head", nargs="?", default="WORKTREE")
    parser.add_argument("--ci", nargs=4, metavar=("EVENT", "BASE_SHA", "HEAD_SHA", "TESTED_SHA"))
    args = parser.parse_args()
    if args.ci:
        require(args.head == "WORKTREE", "do not combine a standalone revision with --ci")
        require(args.ci[0] in {"pull_request", "push", "workflow_dispatch"}, "unsupported event")
        verify_event(*args.ci)
    else:
        verify(args.head)
