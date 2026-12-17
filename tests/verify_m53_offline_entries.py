"""Validate the blank M5.3 register and native entry/component graph; never run a miniapp.

For use only in an isolated checkout with fixture or placeholder builds. No network,
arbitrary input paths, external settings or upload receipt outputs.
"""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("customer", "staff")
TITLE = {"customer": "NewPet 顾客端", "staff": "NewPet 店员端"}
IDS = {
    "placeholder": {role: f"YOUR_{role.upper()}_APPID" for role in ROLES},
    "synthetic": {"customer": "wx7100000000000011", "staff": "wx7200000000000022"},
}
ANCHORS = {
    "customer": {"customer-history": "./CustomerHistory", "customer-wallet": "./CustomerWallet"},
    "staff": {"staff-boarding": "./StaffBoarding", "staff-performance": "./StaffPerformance"},
}
REGISTER = ROOT / "docs/execution/templates/m5-3-release-register.csv"


class FixtureError(ValueError):
    """Only emit fixed, non-input-derived category names."""


def need(yes, category):
    if not yes:
        raise FixtureError(category)


def regular(path, directory=False):
    attrs = path.lstat()
    need(not (stat.S_ISLNK(attrs.st_mode) or
              getattr(attrs, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)), "linked-path")
    need(stat.S_ISDIR(attrs.st_mode) if directory else stat.S_ISREG(attrs.st_mode) and attrs.st_size > 0,
         "missing-native-file")
    return path


def read_file(root, rel):
    # rel is already normalized or a fixed constant; reject links on every hop before opening a file.
    path = regular(root, directory=True)
    parts = PurePosixPath(rel).parts
    for part in parts[:-1]:
        path = regular(path / part, directory=True)
    return regular(path / parts[-1])


def one_object(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs), "duplicate-json-key")
    return obj


def read_json(path):
    obj = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=one_object)
    need(isinstance(obj, dict), "invalid-json-object")
    return obj


def check_register(path):
    both = set(ROLES)
    slots = {s: both for s in ("registration", "domains", "media", "build", "qa-device", "privacy", "upload", "review")}
    slots.update({s: {"shared"} for s in ("target", "scope", "protected-policy", "backend-effective",
                                          "paired-receipt", "rollback")})
    slots.update({s: {"customer"} for s in ("account-c-a", "account-c-b")})
    slots.update({s: {"staff"} for s in ("account-s-a", "account-o-a", "account-s-b")})
    owners, areas = {}, {}
    for names, owner, area in (
        (("target", "scope"), "release_owner", "scope"),
        (("protected-policy",), "release_owner", "config"),
        (("backend-effective",), "backend_owner", "config"),
        (("registration", "domains"), "wechat_admin", "config"),
        (("media",), "storage_owner", "config"),
        (("account-c-a", "account-c-b", "account-s-a", "account-o-a", "account-s-b"), "qa_owner", "accounts"),
        (("build", "paired-receipt"), "protected_ci", "build"),
        (("qa-device",), "qa_owner", "accept"),
        (("privacy", "rollback"), "release_owner", "accept"),
        (("upload", "review"), "wechat_admin", "review"),
    ):
        for name in names:
            owners[name], areas[name] = owner, area
    seen, keys, count = defaultdict(set), set(), 0
    with path.open(encoding="utf-8", newline="") as f:
        rows = csv.DictReader(f)
        need(rows.fieldnames == ["slot", "audience", "authority", "receipt_key", "state"], "register-columns")
        for row in rows:
            need(None not in row and all(row.values()), "register-width")
            s, role, owner, key, state = (row[k] for k in rows.fieldnames)
            need(s in slots and role in slots[s] and role not in seen[s], "register-slot")
            need(owner == owners[s], "register-owner")
            expected = ("unprovisioned" if s.startswith("account-") else
                        "not_run" if s in {"media", "qa-device", "rollback", "upload", "review"} else "not_collected")
            need(state == expected, "not-an-empty-template")
            parts = key.split("/")
            need(len(parts) == 3 and parts[1] == role and parts[0] == areas[s] and
                 re.fullmatch(r"[a-z]+(?:-[a-z]+)*", parts[2]) and key not in keys, "register-receipt-key")
            seen[s].add(role)
            keys.add(key)
            count += 1
    need(dict(seen) == slots, "incomplete-register")
    return count


def logical(value):
    return isinstance(value, str) and re.fullmatch(r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+", value)


def component(entry, ref):
    # This fixture uses only local components. Future plugins / packages require a separate review.
    need(isinstance(ref, str) and re.fullmatch(r"[A-Za-z0-9_./-]+", ref) and not ref.startswith("//"),
         "unsupported-component-ref")
    if ref.startswith("/"):
        name = ref[1:]
    else:
        need(ref.startswith(("./", "../")), "unsupported-component-ref")
        name = posixpath.join(posixpath.dirname(entry), ref)
    target = posixpath.normpath(name)
    need(logical(target), "out-of-package-component")
    return target


def check_role(role, app, profile):
    return check_native_entry(role, app / "src", app / "dist/build/mp-weixin", IDS[profile][role])


def check_native_entry(role, source, root, expected_id):
    p = read_json(read_file(root, "project.config.json"))
    # Check the expected audience before scanning. Never print the ID or package contents.
    need(p.get("appid") == expected_id, "not-the-requested-fixture")
    m = read_json(read_file(source, "manifest.json"))
    native = m.get("mp-weixin")
    need(isinstance(native, dict) and native.get("appid") == IDS["placeholder"][role] and
         isinstance(native.get("setting"), dict) and native["setting"].get("urlCheck") is True, "source-manifest")
    need(m.get("name") == TITLE[role] == p.get("projectname") and p.get("compileType") == "miniprogram" and
         isinstance(p.get("setting"), dict) and p["setting"].get("urlCheck") is True, "compiled-project")
    need(native["setting"].get("ignoreDevUnusedFiles") is False and
         p["setting"].get("ignoreDevUnusedFiles") is False, "dev-dependency-pruning")
    need(p.get("miniprogramRoot", "./") in ("", ".", "./") and
         not (root / "project.private.config.json").exists(), "root-override")
    app_json = read_json(read_file(root, "app.json"))
    read_file(root, "app.js")
    source_pages = read_json(read_file(source, "pages.json"))
    # Do not silently ignore unimplemented package/redirect forms.
    for obj in (source_pages, app_json):
        need(all(obj.get(key, []) == [] for key in ("subPackages", "subpackages")), "subpackages-need-review")
    definitions = source_pages.get("pages")
    need(isinstance(definitions, list) and all(isinstance(p, dict) and logical(p.get("path"))
                                              for p in definitions), "source-pages")
    pages = [d["path"] for d in definitions]
    need(pages and len(set(pages)) == len(pages) and pages[0] == "pages/index/index" and
         app_json.get("pages") == pages and app_json.get("entryPagePath", pages[0]) == pages[0], "native-route-order")
    need(definitions[0].get("style", {}).get("navigationBarTitleText") == TITLE[role], "source-home-title")
    pending = [(p, False) for p in pages]
    seen, edges = set(), 0

    def add_edges(entry, declared):
        nonlocal edges
        need(isinstance(declared, dict), "component-map")
        for ref in declared.values():
            pending.append((component(entry, ref), True))
            edges += 1

    add_edges("", app_json.get("usingComponents", {}))
    while pending:
        entry, is_component = pending.pop()
        if (entry, is_component) in seen:
            continue
        seen.add((entry, is_component))
        for ext in (".js", ".wxml"):
            read_file(root, entry + ext)
        config = read_json(read_file(root, entry + ".json"))
        need(config.get("component") is True if is_component else config.get("component", False) is False,
             "native-object-kind")
        refs = config.get("usingComponents", {})
        if entry == pages[0]:
            need(config.get("navigationBarTitleText") == TITLE[role] and isinstance(refs, dict) and
                 all(refs.get(k) == v for k, v in ANCHORS[role].items()) and
                 not set(ANCHORS["customer" if role == "staff" else "staff"]) & set(refs), "home-audience")
        add_edges(entry, refs)
    return {"pages": len(pages), "components": sum(component_kind for _, component_kind in seen), "refs": edges}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=sorted(IDS), required=True,
                        help="expected offline build inputs; mismatched artifacts are refused")
    profile = parser.parse_args().profile
    try:
        slots = check_register(REGISTER)
        apps = {r: ROOT / "apps" / f"{r}-miniapp" for r in ROLES}
        c, s = ((apps[r] / "dist/build/mp-weixin").resolve() for r in ROLES)
        need(not c.is_relative_to(s) and not s.is_relative_to(c), "overlapping-fixture-packages")
        roles = {r: check_role(r, apps[r], profile) for r in ROLES}
    except FixtureError as exc:
        print("M5.3 fixture blocked:", str(exc), file=sys.stderr)
        return 1
    except (OSError, UnicodeError, ValueError, TypeError, AttributeError, KeyError, csv.Error):
        print("M5.3 fixture blocked: missing-or-invalid-input", file=sys.stderr)
        return 1
    print(json.dumps({"scope": "offline_entry_graph_only", "fixture": profile, "empty_register_slots": slots,
                      "entries": roles, "release_ready": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
