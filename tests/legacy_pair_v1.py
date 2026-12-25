# Historical v1 fixture suite only, not the active builder.
"""Build or verify a matched pair of TEST-only WeChat projects. Never upload or sign."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from check_miniapp_release import GateError, APPID, inspect_artifact
ROLES=("customer","staff")

def appid_pair(value, label):
    if not isinstance(value, dict) or set(value) != set(ROLES):
        raise GateError(f"{label}: both audience mappings must be defined")
    if any(not isinstance(appid, str) or not APPID.fullmatch(appid) for appid in value.values()):
        raise GateError(f"{label}: placeholder, tourist or invalid AppID")
    if len(set(value.values())) != len(ROLES):
        raise GateError(f"{label}: customer and staff AppIDs must differ")
    return value




ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from verify_m53_offline_entries import (  # noqa: E402
    IDS, FixtureError, check_native_entry, need, read_file, read_json, regular,
)
from verify_release_guard import CUSTOMER, STAFF, TEST  # noqa: E402

SYNTHETIC_IDS = {*IDS["synthetic"].values(), CUSTOMER, STAFF, TEST}
INPUTS = ("package.json", "package-lock.json", "contracts/openapi.batch-a.json",
          "apps/shared", "apps/customer-miniapp", "apps/staff-miniapp")
FIXTURE_API = "https://api.fixture.invalid/api/v1"
DOMAIN = re.compile(r"https://((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63})/api/v1")
LOCAL_FLAGS = ("SUPPLEMENT_POSTING", "SETTLEMENT_POSTING", "REFUND_READING", "REFUND_POSTING")
APP_VARS = {role: f"NEWPET_TEST_{role.upper()}_APPID" for role in ROLES}


def target_config(target):
    if target is None:
        return "synthetic", IDS["synthetic"], FIXTURE_API

    need(not target.resolve().is_relative_to(ROOT), "target-must-be-private")
    config = read_json(regular(target))
    need(set(config) == {"auth_environment", "mock_auth_enabled", "appids", "api_base"}
         and config["auth_environment"] == "integration" and config["mock_auth_enabled"] is False,
         "expected-integration-without-mock-auth")
    ids = appid_pair(config["appids"], "target")
    api = config["api_base"]
    # These are separately supplied test-build settings, never read from either artifact.
    need(all(os.environ.get(key) == ids[role] for role, key in APP_VARS.items()) and
         os.environ.get("VITE_NEWPET_API_BASE") == api, "test-settings-differ-from-target")
    validate_test_values(ids, api)
    return "integration", ids, api


def validate_test_values(ids, api):
    need(not set(ids.values()) & SYNTHETIC_IDS, "synthetic-id-not-allowed")
    validate_api(api)


def validate_api(api):
    match = isinstance(api, str) and DOMAIN.fullmatch(api)
    need(match and len(match[1]) <= 253 and not match[1].endswith(
        (".invalid", ".test", ".example", ".localhost", ".local")), "expected-https-api-base")


def build_env(work, ids, api):
    # Do not let Vite spread arbitrary environment variables (including local paths)
    # into an imported miniapp. Explicitly fold the existing dev-only flags to false.
    allowed = {"PATH", "PATHEXT", "COMSPEC", "SYSTEMROOT", "WINDIR", "TMP", "TEMP",
               "TMPDIR", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME", "NPM_CONFIG_CACHE"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env.update({APP_VARS[role]: ids[role] for role in ROLES})
    env.update({"VITE_NEWPET_LOCAL_" + name: "false" for name in LOCAL_FLAGS})
    # npm offline mode does not suppress uni-app's independent update/network probe.
    env.update(CI="true", VITE_NEWPET_API_BASE=api, NEWPET_TEST_PAIR_BUILD="1", npm_config_offline="true",
               npm_config_userconfig=str(work / "empty-user-config"),
               npm_config_globalconfig=str(work / "empty-global-config"),
               npm_config_update_notifier="false")
    return env


def run(args, label, cwd=ROOT, env=None):
    # Never forward compiler output, absolute paths or the supplied config to shared logs.
    proc = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=600)
    need(proc.returncode == 0, label)
    return proc.stdout


def source_commit():
    sha = run(["git", "rev-parse", "HEAD"], "git-checkout-required").decode().strip()
    need(re.fullmatch(r"[0-9a-f]{40}", sha), "git-commit-required")
    run(["git", "diff", "--quiet", sha, "--", "scripts/miniapp_test_pair.py",
         "scripts/check_miniapp_release.py", "tests/verify_m53_offline_entries.py",
         "tests/verify_release_guard.py"], "modified-checker")
    return sha


def export_inputs(commit, work):
    # No old dist, ignored .env, project overrides, or stray local files from a checkout.
    raw = run(["git", "-c", "core.autocrlf=false", "archive", "--format=zip", commit,
               "--", *INPUTS], "cannot-export-build-inputs")
    with ZipFile(BytesIO(raw)) as source:
        for entry in source.infolist():
            name = PurePosixPath(entry.filename)
            need(not name.is_absolute() and all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", p)
                 and p.lower() not in {"dist", "node_modules", "project.private.config.json"}
                 for p in name.parts) and not stat.S_ISLNK(entry.external_attr >> 16),
                 "unsupported-build-input")
            source.extract(entry, work)


def compile_pair(work, out, ids, api):
    env = build_env(work, ids, api)
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    need(npm and run(["node", "-v"], "node-unavailable", work, env).startswith(b"v22."), "node-22-required")
    run([npm, "ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund"],
        "offline-npm-ci-failed", work, env)
    run([npm, "run", "build:miniapps"], "miniapp-build-failed", work, env)
    out.mkdir()
    for role in ROLES:
        app = work / "apps" / f"{role}-miniapp"
        native = app
        for part in ("dist", "build", "mp-weixin"):
            native = regular(native / part, directory=True)
        native.rename(out / role)


def inspect_files(root):
    regular(root, directory=True)
    count = 0
    for path in root.iterdir():
        attrs = path.lstat()
        if stat.S_ISDIR(attrs.st_mode):
            count += inspect_files(path)
        else:
            regular(path)
            need(attrs.st_nlink == 1 and path.suffix in {".json", ".js", ".wxml", ".wxss"}
                 and not path.name.startswith(".") and path.name.lower() != "project.private.config.json",
                 "unexpected-native-file")
            if path.suffix == ".js":
                content = path.read_bytes()
                need(b"VITE_ROOT_DIR" not in content and b"VITE_NEWPET_LOCAL_" not in content,
                     "unresolved-build-environment")
            count += 1
    need(count, "empty-native-directory")
    return count


def manifest(pair, work, commit, target):
    profile, ids, api = target
    projects = {}
    for role in ROLES:
        native = pair / role
        count = inspect_files(native)
        src = ROOT / "tests/fixtures/legacy-pair" / role / "src"
        graph = check_native_entry(role, src, native, ids[role])
        bundle = read_file(native, "common/vendor.js").read_text(encoding="utf-8")
        need(re.findall(r'"(https://[^"\\\s]+/api/v1)"', bundle) == [api], "unexpected-compiled-api-base")
        _, digest = inspect_artifact(native)
        projects[role] = {"files": count, "entry_graph": graph, "tree_sha256": digest}
    # Deliberately NOT artifact_tree_sha256: this is never a production release receipt.
    data = {"format": "newpet-test-pair-v1", "profile": profile, "source_commit": commit,
            "projects": projects, "release_ready": False}
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


def verify(pair, work, commit, target, expected):
    regular(pair, directory=True)
    need({p.name for p in pair.iterdir()} == {"pair.json", *ROLES}, "unexpected-pair-layout")
    index_file = read_file(pair, "pair.json")
    need(index_file.stat().st_nlink == 1, "unexpected-pair-link")
    index = index_file.read_bytes()
    need(sha256(index).hexdigest() == expected, "unexpected-pair-digest")
    need(index == manifest(pair, work, commit, target), "pair-changed")


def prepare(args):
    target = target_config(args.target)
    commit = source_commit()
    pair = args.directory.absolute()
    need(not pair.resolve().is_relative_to(ROOT), "output-must-be-outside-checkout")
    regular(pair.parent, directory=True)
    if args.action == "build":
        need(not os.path.lexists(pair), "output-already-exists")
    with TemporaryDirectory(prefix="newpet-pair-", dir=pair.parent if args.action == "build" else None) as tmp:
        stage = Path(tmp)
        work = stage / "source"
        export_inputs(commit, work)
        if args.action == "build":
            out = stage / "pair"
            compile_pair(work, out, *target[1:])
            index = manifest(out, work, commit, target)
            (out / "pair.json").write_bytes(index)
            expected = sha256(index).hexdigest()
            verify(out, work, commit, target, expected)
            need(not os.path.lexists(pair), "output-already-exists")
            out.rename(pair)
        else:
            expected = args.sha256
            verify(pair, work, commit, target, expected)
    return {"profile": target[0], "source_commit": commit, "pair_sha256": expected, "release_ready": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("build", "verify"):
        command = actions.add_parser(name)
        command.add_argument("--directory", required=True, type=Path)
        mode = command.add_mutually_exclusive_group(required=True)
        mode.add_argument("--synthetic", action="store_true", help="fixed offline fixtures; not for devices")
        mode.add_argument("--target", type=Path, help="external, approved test settings only")
        if name == "verify":
            command.add_argument("--sha256", required=True, help="independently retained pair digest")
    try:
        print(json.dumps(prepare(parser.parse_args()), sort_keys=True))
    except (FixtureError, GateError) as exc:
        print("Test pair rejected:", exc, file=sys.stderr)
        return 1
    except (OSError, UnicodeError, ValueError, TypeError, KeyError, AttributeError, BadZipFile,
            subprocess.SubprocessError):
        print("Test pair rejected: missing, invalid or unavailable input.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit("Historical fixtures only. Use scripts/miniapp_test_pair.py for the current single application.")
