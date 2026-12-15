"""Validate a locally approved, frozen NewPet 75f051d handoff without starting services."""
import argparse
import io
import json
import re
import sys
from hashlib import sha1, sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

# Load only the trusted adjacent repository module, including under Python -I.
_support_spec = spec_from_file_location("approved_local_manifest", Path(__file__).with_name("approved_manifest.py"))
approved = module_from_spec(_support_spec)
_support_spec.loader.exec_module(approved)

REV = approved.REVISION
TREE = "df6745f85dd7b01394266098fd746902a8fb6a1c"
need = approved.need

# Narrow static check in already hash-locked artifacts, not a JS parser or a
# network permission scanner. The developer HTTP loopback fallback is out of scope.
MINI_API_PLACEHOLDER = b"https://api.fixture.invalid/api/v1"
MINI_API_FILES = (
    "customer/common/vendor.js",
    "staff/common/vendor.js",
    "staff/pages/index/local-supplement.js",
    "staff/pages/index/refund-work.js",
)
HTTPS_API_BASE = re.compile(rb"""https://[^/\s"'\x60<>]+/api/v1(?=[/?#\s"'\x60<>]|$)""",
                            re.IGNORECASE)

def digest(data):
    return sha256(data).hexdigest()


def git_object(kind, data):
    # SHA-1 is only the Git object ID; SHA-256 pins the actual file bytes.
    header = kind + b" " + str(len(data)).encode() + b"\0"
    return sha1(header + data, usedforsecurity=False).digest()


def git_tree(nodes):
    records = []
    for name, item in nodes.items():
        key = name.encode()
        if isinstance(item, dict):
            mode, oid, order = "40000", git_tree(item), key + b"/"
        else:
            mode, oid = item
            order = key
        records.append((order, mode.encode() + b" " + key + b"\0" + oid))
    return git_object(b"tree", b"".join(record for _, record in sorted(records)))


def source_zip(z, manifest, source_pin):
    header = json.loads(manifest)
    index = header["archive"]
    path, length, expected = source_pin
    need((index["name"], index["bytes"], index["sha256"]) ==
         (PurePosixPath(path).name, length, expected), "source_index")
    need(z.comment == REV.encode() and header["source_commit"] == REV and
         header["source_tree"] == TREE, "revision")
    rows = header["files"]
    prefix = index["prefix"]
    names = {prefix + r["path"] for r in rows}
    need(len(rows) == len(names) == 408 and
         {x.filename for x in z.infolist() if not x.is_dir()} == names, "source_members")
    nodes, source_hashes = {}, {}
    for row in rows:
        name = row["path"]
        member = z.getinfo(prefix + name)
        raw = z.read(member)
        need(len(raw) == row["zip_size"] and digest(raw) == row["zip_sha256"], "source_bytes")
        # The only git-archive transformation in this delivery.
        blob = raw.replace(b"\r\n", b"\n") if name == "backend/mvnw.cmd" else raw
        oid = git_object(b"blob", blob)
        source_hashes[name] = digest(blob)
        need(source_hashes[name] == row["git_blob_sha256"] and len(blob) == row["git_blob_size"]
             and oid.hex() == row["git_blob_sha1"], "blob")
        mode = "100755" if (member.external_attr >> 16) & 0o111 else "100644"
        need(row["git_mode"] == mode, "mode")
        *parts, base = name.split("/")
        node = nodes
        for part in parts:
            node = node.setdefault(part, {})
        node[base] = (mode, oid)
    need(git_tree(nodes).hex() == TREE, "tree")
    return source_hashes


def server_zip(z, manifest, hashes, jar_sha256):
    need(set(z.namelist()) == {"server.jar", "server-test-plan.json"} and
         z.read("server-test-plan.json") == manifest, "server_members")
    plan = json.loads(manifest)
    need(plan["source_revision"] == REV and plan["java"] == 21 and
         all(plan[k] is False for k in ("deployment_authorized", "release_ready", "service_started")),
         "server_scope")
    binary = z.read("server.jar")
    need(digest(binary) == plan["server_jar_sha256"] == jar_sha256, "jar")
    resources = plan["resource_sha256"]
    need(len(resources) == 4, "resources")
    with ZipFile(io.BytesIO(binary)) as jar:
        for name, pin in resources.items():
            content = jar.read("BOOT-INF/classes/" + name)
            need(digest(content) == pin == hashes["backend/src/main/resources/" + name], "jar_source")
    return len(resources)


def mini_zip(z, manifest):
    need(z.read("pair.json") == manifest, "mini_index")
    pair = json.loads(manifest)
    need(pair["source_commit"] == REV and pair["profile"] == "synthetic" and
         pair["release_ready"] is False, "mini_scope")
    counts, found = {}, {}
    paths = sorted(z.namelist())
    for role, expected in (("customer", 44), ("staff", 78)):
        prefix = role + "/"
        project = pair["projects"][role]
        items = []
        for path in paths:
            if path.startswith(prefix):
                content = z.read(path)
                items.append([path[len(prefix):], digest(content)])
                if path.endswith(".js") and (bases := HTTPS_API_BASE.findall(content)):
                    found[path] = bases
        counts[role] = len(items)
        need(len(items) == project["files"] == expected and
             digest(json.dumps(items, separators=(",", ":")).encode()) == project["tree_sha256"],
             "mini_tree")
        need(json.loads(z.read(prefix + "project.config.json"))["setting"]["urlCheck"] is True,
             "mini_profile")
    need(len(z.infolist()) == sum(counts.values()) + 1, "mini_members")
    need(found == {name: [MINI_API_PLACEHOLDER] for name in MINI_API_FILES},
         "mini_static_https_api_bases")
    return counts, len(found)


def inventory(raw_root, manifest_path, expected_manifest_sha256):
    report = {"schema": "newpet-local-inventory/2", "scope": "approved_local_bytes_only",
              "expected_revision": REV, "ok": False, "release_ready": False,
              "deployment_authorized": False, "tests_rerun": False}
    stage = "manifest"
    try:
        root, pins, jar_sha256, _, _ = approved.load_manifest(raw_root, manifest_path, expected_manifest_sha256)
        inputs = {}
        for stage in approved.INVENTORY_KEYS[:11]:
            inputs[stage] = approved.pinned(root, pins[stage])
        stage = "sums"
        expected = [f"{pins[key][2]}  {PurePosixPath(pins[key][0]).name}"
                    for key in approved.INVENTORY_KEYS[:8]]
        need(inputs["sums"].decode().splitlines() == expected, "sums")
        for stage in approved.INVENTORY_KEYS[11:]:
            approved.pinned(root, pins[stage])
        for stage in ("source", "server", "mini"):
            with ZipFile(io.BytesIO(inputs[stage])) as z:
                need(len(set(z.namelist())) == len(z.infolist()), "duplicates")
                if stage == "source":
                    hashes = source_zip(z, inputs["source_index"], pins["source"])
                elif stage == "server":
                    resources = server_zip(z, inputs["server_index"], hashes, jar_sha256)
                else:
                    counts, static_bases = mini_zip(z, inputs["mini_index"])
        report.update(ok=True, git_tree=TREE, source_files=len(hashes), jar_resources=resources,
                      mini_files=counts, mini_static_https_api_bases=static_bases,
                      receipts=3, checked_inputs=len(approved.INVENTORY_KEYS))
    except approved.Rejected as exc:
        report.update(failed_item=stage, error=str(exc))
    except FileNotFoundError:
        report.update(failed_item=stage, error="missing")
    except OSError:
        report.update(failed_item=stage, error="read_failed")
    except Exception:
        # Do not serialize input paths, pinned digests, exception text or receipt payloads.
        report.update(failed_item=stage, error="verification_error")
    return report


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, '{"ok":false,"error":"usage","release_ready":false}\n')


def main():
    parser = Parser(prog="verify_newpet_inventory.py", allow_abbrev=False, description=__doc__)
    for flag, help_text in (
        ("root", "absolute local directory of the handoff"),
        ("manifest", "independent approved JSON, outside the handoff"),
        ("expect-manifest-sha256", "independently supplied full SHA-256 of the approved JSON"),
    ):
        parser.add_argument("--" + flag, required=True, action="append", help=help_text)
    args = parser.parse_args()
    if any(len(values) != 1 for values in vars(args).values()):
        parser.error("one value per option required")
    result = inventory(args.root[0], args.manifest[0], args.expect_manifest_sha256[0])
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
