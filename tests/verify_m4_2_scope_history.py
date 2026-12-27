"""Replay C2/M4.2 event histories in a scratch clone, never in the caller's checkout."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "tests/verify_m3_2_c2_scope.py"
SETTINGS = runpy.run_path(str(GUARD))
BASE = SETTINGS["BASE"]
MIGRATIONS = SETTINGS["MIGRATIONS"]
PRE_M42 = "b4fd7255e4a8412af5adca6f6ec3104ef99dd1da"


def replay():
    env = {**os.environ, "PYTHONUTF8": "1"}
    with tempfile.TemporaryDirectory(prefix="m42-scope-") as folder:
        repo = Path(folder) / "proof"
        subprocess.check_call(
            ["git", "clone", "--quiet", "--no-hardlinks", "--no-checkout", str(ROOT), str(repo)], env=env
        )
        idx_env = {**env, "GIT_INDEX_FILE": str(repo / ".git/replay-index")}

        def git(*args, data=None, alternate=False):
            return subprocess.check_output(
                ["git", *args], cwd=repo, input=data, env=idx_env if alternate else env
            ).decode("utf-8").strip()

        git("config", "user.name", "M4.2 Local Replay")
        git("config", "user.email", "verify@localhost")
        git("config", "core.autocrlf", "false")
        # Always test the candidate verifier bytes, even against a historic tree.
        git("checkout", "--quiet", "--detach", PRE_M42)
        trusted = repo / "tests/m4_2_scope_replay_copy.py"
        trusted.write_bytes(GUARD.read_bytes())
        approved = SETTINGS["APPROVED"]

        def introduced_at(commit):
            diff = git("diff", "--name-status", "--no-renames", BASE, commit, "--")
            return {file: status for status, file in (line.split("\t", 1) for line in diff.splitlines())} == approved

        original = next(
            rev for rev in git("rev-list", "--first-parent", PRE_M42).splitlines()
            if introduced_at(rev)
        )
        policy_tip = git("rev-parse", "HEAD")
        # Replay the actual M4.2 post-image, not an unrelated future HEAD that
        # may legitimately contain later contract stages and migrations.
        review_tip = "630f6e7f7f00ac5baf78d63d0acb9240853dc55b"
        assert git("merge-base", PRE_M42, review_tip)==PRE_M42
        assert policy_tip == PRE_M42 and review_tip != PRE_M42
        approved_tree = git("rev-parse", review_tip + "^{tree}")

        def commit(tree, label, *parents):
            args = [arg for parent in parents for arg in ("-p", parent)]
            return git("commit-tree", tree, *args, data=(label + "\n").encode())

        def modified(parent, files):
            git("read-tree", parent, alternate=True)
            for pathname, mode, source in files:
                blob = git("hash-object", "-w", "--stdin", data=source) if isinstance(source, bytes) else source
                git("update-index", "--add", "--cacheinfo", f"{mode},{blob},{pathname}", alternate=True)
            return git("write-tree", alternate=True)

        def changed(parent, p, source, mode="100644"):
            return commit(modified(parent, [(p, mode, source)]), "Local scope replay", parent)

        c2_source = commit(git("rev-parse", original + "^{tree}"), "Original C2 source", BASE)
        c2_merge = commit(git("rev-parse", original + "^{tree}"), "Original C2 PR merge", BASE, c2_source)
        m42_squash = commit(approved_tree, "M4.2 squash on main", PRE_M42)
        m42_pr = commit(approved_tree, "M4.2 PR merge", PRE_M42, review_tip)
        later = changed(m42_squash, "docs/m42-replay-example.md", b"Later independent documentation.\n")
        later_pr = commit(git("rev-parse", later + "^{tree}"), "Later PR merge", m42_squash, later)
        stale = changed(PRE_M42, "docs/m42-replay-stale.md", b"Independent PR forked before M4.2.\n")
        stale_tree = modified(m42_squash, [
            ("docs/m42-replay-stale.md", "100644", git("rev-parse", stale + ":docs/m42-replay-stale.md"))
        ])
        stale_pr = commit(stale_tree, "Later PR from pre-M4.2 branch", m42_squash, stale)
        op = "contracts/openapi.batch-a.json"
        auth = "contracts/authorization-matrix.csv"
        pr_older_partial = changed(PRE_M42, op, git("rev-parse", review_tip + ":" + op))
        overwritten_openapi = changed(m42_squash, op, b"not the approved OpenAPI bytes\n")
        overwritten_auth = changed(m42_squash, auth, b"not the approved matrix bytes\n")
        renamed = changed(m42_squash, "contracts/unapproved.json", b"{}\n")
        executable = changed(m42_squash, auth, git("rev-parse", review_tip + ":" + auth), "100755")
        v001 = changed(m42_squash, MIGRATIONS + "V001__newpet_batch_a_core.sql", b"unapproved change\n")
        v002 = changed(m42_squash, MIGRATIONS + "V002__newpet_batch_a_runtime_foundations.sql", b"unapproved change\n")
        v003 = changed(m42_squash, SETTINGS["NEW"], b"unapproved V003 change\n")
        v004 = changed(m42_squash, MIGRATIONS + "V004__replay_fixture.sql", b"-- unauthorized fixture\n")
        restored_paths = [(p, "100644", git("rev-parse", PRE_M42 + ":" + p))
                          for p in SETTINGS["M42_CONTRACT_SHA256"]]
        reverted = commit(modified(m42_squash, restored_paths), "Attempt to revert reviewed contract", m42_squash)
        hidden = commit(approved_tree, "Restore after forbidden mainline commit", v004)
        hidden_later = commit(approved_tree, "Ordinary PR after hidden scope violation", hidden)
        hidden_pr = commit(approved_tree, "Merge later after hidden scope violation", hidden, hidden_later)
        fake_resolved = commit(git("rev-parse", PRE_M42 + "^{tree}"),
                               "Wrong M4.2 merge tree", m42_squash, stale)
        cases = [
            ("original C2 PR", "pull_request", BASE, c2_source, c2_merge, None),
            ("original C2 push", "push", BASE, c2_merge, c2_merge, None),
            ("original C2 dispatch", "workflow_dispatch", BASE, c2_merge, c2_merge, None),
            ("M4.2 introducing PR", "pull_request", PRE_M42, review_tip, m42_pr, None),
            ("M4.2 squash push", "push", PRE_M42, m42_squash, m42_squash, None),
            ("M4.2 merge push", "push", PRE_M42, m42_pr, m42_pr, None),
            ("M4.2 multi-commit push", "push", PRE_M42, review_tip, review_tip, None),
            ("M4.2 dispatch", "workflow_dispatch", PRE_M42, m42_squash, m42_squash, None),
            ("later same-epoch PR", "pull_request", m42_squash, later, later_pr, None),
            ("later PR forked pre-M4.2", "pull_request", m42_squash, stale, stale_pr, None),
            ("later unrelated push", "push", m42_squash, later, later, None),
            ("later dispatch", "workflow_dispatch", m42_squash, later, later, None),
            ("partially added allowlist", "push", PRE_M42, pr_older_partial, pr_older_partial, "unauthorized"),
            ("approved OpenAPI bytes not interchangeable", "push", m42_squash, overwritten_openapi, overwritten_openapi, op),
            ("approved CSV bytes not interchangeable", "push", m42_squash, overwritten_auth, overwritten_auth, auth),
            ("other contract filename denied", "push", m42_squash, renamed, renamed, "unauthorized"),
            ("executable mode denied", "push", m42_squash, executable, executable, "nonexecutable"),
            ("V001 change denied", "push", m42_squash, v001, v001, "V001"),
            ("V002 change denied", "push", m42_squash, v002, v002, "V002"),
            ("V003 bytes pinned", "push", m42_squash, v003, v003, "V003"),
            ("V004 addition denied", "push", m42_squash, v004, v004, "V004"),
            ("legacy snapshot revert denied", "push", m42_squash, reverted, reverted, "cannot be reverted"),
            ("push cannot hide an intermediate migration", "push", m42_squash, hidden, hidden, "V004"),
            ("later PR cannot hide a historical migration", "pull_request", hidden, hidden_later, hidden_pr, "V004"),
            ("tested merge cannot roll back approved snapshot", "pull_request", m42_squash, stale, fake_resolved, "did not preserve"),
        ]
        for label, event, before, head, tested, err in cases:
            git("checkout", "--quiet", "--detach", tested)
            result = subprocess.run([sys.executable, "-B", str(trusted), "--ci", event, before, head, tested],
                                    cwd=repo, env=env, capture_output=True, text=True, encoding="utf-8")
            outcome = result.stdout + result.stderr
            if err is None:
                assert result.returncode == 0 and f"PASS C2 {event}" in outcome, (label, outcome)
            else:
                assert result.returncode != 0 and "C2 scope failed" in outcome and err in outcome, (label, outcome)
            print(f"PASS {label}", flush=True)
        print(f"PASS {len(cases)} actual guard calls on isolated Git event histories.")


if __name__ == "__main__":
    replay()