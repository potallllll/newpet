"""Check the offline archive and its manifest boundary with invented data only."""
import importlib.util
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ENTRY = Path(__file__).resolve().parents[1] / "scripts/local_delivery_review/verify_newpet_inventory.py"
spec = importlib.util.spec_from_file_location("inventory", ENTRY)
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


def command(*args):
    cp = subprocess.run([sys.executable, "-I", "-B", str(ENTRY), *args],
                        capture_output=True, timeout=30, check=False)
    # The CLI returns one JSON record; no path-bearing tracebacks on either channel.
    stream = cp.stderr if cp.returncode == 2 else cp.stdout
    if (cp.stdout if cp.returncode == 2 else cp.stderr) or len(stream.splitlines()) != 1:
        raise AssertionError("unexpected command output")
    return cp.returncode, json.loads(stream)


def mini_fixture(replacements=None):
    """Tiny in-memory ZIP exercised by production logic; never touches frozen inputs."""
    placeholder = b'let base = "https://api.fixture.invalid/api/v1";'
    fallback = b'let result = base || (dev ? "http://127.0.0.1:8080/api/v1" : "");'
    sources = {
        "customer/common/vendor.js": placeholder + fallback,
        "staff/common/vendor.js": placeholder + fallback,
        "staff/pages/index/local-supplement.js": placeholder,
        "staff/pages/index/refund-work.js": placeholder,
    }
    sources.update(replacements or {})
    pair = {"source_commit": v.REV, "profile": "synthetic", "release_ready": False, "projects": {}}
    for role, count in (("customer", 44), ("staff", 78)):
        prefix = role + "/"
        sources[prefix + "project.config.json"] = b'{"setting":{"urlCheck":true}}'
        filler = count - sum(p.startswith(prefix) for p in sources)
        for n in range(filler):
            sources[f"{prefix}test-{n}.js"] = b""
        rows = [[p[len(prefix):], v.digest(content)]
                for p, content in sorted(sources.items()) if p.startswith(prefix)]
        pair["projects"][role] = {
            "files": len(rows), "tree_sha256": v.digest(json.dumps(rows, separators=(",", ":")).encode())
        }
    manifest = json.dumps(pair).encode()
    archive = io.BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr("pair.json", manifest)
        for path, content in sources.items():
            z.writestr(path, content)
    return archive, manifest


class Offline(unittest.TestCase):
    def test_required_and_duplicate_options(self):
        args = ("--root", "sample-root", "--manifest", "sample.json",
                "--expect-manifest-sha256", "a" * 64)
        for flags in [(), ("--roo", "sample"), args + ("--root", "second-root"),
                      args + ("--manifest", "second.json"),
                      args + ("--expect-manifest-sha256", "b" * 64)]:
            self.assertEqual(command(*flags), (2, {"ok": False, "error": "usage", "release_ready": False}))

    def test_no_path_in_error(self):
        code, report = command("--root", "SYNTHETIC_MUST_NOT_ECHO",
                               "--manifest", "sample.json", "--expect-manifest-sha256", "a" * 64)
        self.assertEqual(code, 1)
        self.assertEqual(report["error"], "local_absolute_path")
        self.assertNotIn("SYNTHETIC_MUST_NOT_ECHO", json.dumps(report))
        self.assertFalse(report["release_ready"] or report["deployment_authorized"])

    def test_nonlocal_paths_rejected_before_lookup(self):
        with patch.object(Path, "lstat", side_effect=AssertionError("unexpected lookup")):
            for raw in ("", ".", "..", "//example.invalid/share", r"\\example.invalid\share",
                        r"\\?\UNC\example.invalid\share", str(ENTRY.parent / "..")):
                with self.subTest(value=raw), self.assertRaises(v.approved.Rejected):
                    v.approved.local_path(raw)

    def test_no_reparse_or_ordinary_link(self):
        for mode, attr in [(stat.S_IFLNK, 0), (stat.S_IFDIR, stat.FILE_ATTRIBUTE_REPARSE_POINT)]:
            item = SimpleNamespace(st_mode=mode, st_file_attributes=attr)
            with patch.object(Path, "lstat", return_value=item), self.assertRaisesRegex(v.approved.Rejected, "link"):
                v.approved.plain(ENTRY, True)

    def test_exception_does_not_echo_data(self):
        for exc, error in [(OSError("private-value"), "read_failed"),
                           (ValueError("private-value"), "verification_error")]:
            with patch.object(v.approved, "load_manifest", side_effect=exc):
                report = v.inventory("unused", "unused", "a" * 64)
                self.assertEqual(report["error"], error)
                self.assertNotIn("private", json.dumps(report))
                self.assertFalse(report["ok"])

    def test_lengths_checked_before_read(self):
        with patch.object(Path, "open", side_effect=AssertionError("unexpected read")):
            with self.assertRaisesRegex(v.approved.Rejected, "length"):
                v.approved.pinned(ENTRY.parent, (ENTRY.name, 0, "0" * 64))

    def test_git_id_known_vector(self):
        self.assertEqual(v.git_tree({}).hex(), "4b825dc642cb6eb9a060e54bf8d69288fbee4904")

    def test_four_static_bases_with_developer_fallback(self):
        archive, manifest = mini_fixture()
        with ZipFile(archive) as z:
            self.assertEqual(v.mini_zip(z, manifest), ({"customer": 44, "staff": 78}, 4))

    def test_static_bases_reject_missing_changed_duplicate_or_extra(self):
        staff_page = "staff/pages/index/refund-work.js"
        fixture = b'let base = "https://api.fixture.invalid/api/v1";'
        cases = {
            "missing": {staff_page: b''},
            "changed": {staff_page: b'let base = "https://other.fixture.invalid/api/v1";'},
            "duplicate": {staff_page: fixture * 2},
            "extra": {"customer/pages/other.js": fixture},
            "nonmatching_version": {staff_page: b'let base = "https://api.fixture.invalid/api/v10";'},
        }
        for case, values in cases.items():
            with self.subTest(case=case):
                archive, manifest = mini_fixture(values)
                with ZipFile(archive) as z, self.assertRaisesRegex(v.approved.Rejected, "^mini_static_https_api_bases$"):
                    v.mini_zip(z, manifest)


def manifest_example(names):
    rows = {}
    for label in names:
        synthetic_data = label.encode("ascii")
        rows[label] = {"path": f"fixture/{label}.txt", "bytes": len(synthetic_data),
                       "sha256": v.digest(synthetic_data)}
    return {"schema": v.approved.SCHEMA, "revision": v.REV, "snapshot_date": "2001-01-01",
            "server_jar_sha256": "a" * 64,
            "page_summary_marker": "118 项：仅合成测试，无历史业务数据。", "files": rows}


class ManifestTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="newpet-manifest-fixture-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.candidate = self.base / "candidate"
        self.candidate.mkdir()
        self.manifest = self.base / "approved-fixture.json"
        self.labels = tuple(dict.fromkeys(v.approved.INVENTORY_KEYS + v.approved.RECEIPT_KEYS))
        self.fixture = manifest_example(self.labels)

    def write_manifest(self):
        raw = json.dumps(self.fixture).encode("utf-8")
        self.manifest.write_bytes(raw)
        return v.digest(raw)

    def in_cli(self, sha):
        code, report = command("--root", str(self.candidate), "--manifest", str(self.manifest),
                               "--expect-manifest-sha256", sha)
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"] or report["release_ready"] or report["deployment_authorized"])
        self.assertNotIn(self.manifest.name, json.dumps(report))
        self.assertNotIn(sha, json.dumps(report))
        return report

    def test_manifest_is_pinned_before_candidate_files_open(self):
        expected = self.write_manifest()
        self.assertEqual(self.in_cli(expected)["failed_item"], "source")
        self.manifest.write_bytes(self.manifest.read_bytes() + b" ")
        self.assertEqual(self.in_cli(expected)["error"], "manifest_digest")
        self.assertEqual(self.in_cli("0" * 64)["error"], "manifest_expected_digest")

    def test_cannot_use_manifest_from_candidate_tree(self):
        self.manifest = self.candidate / self.manifest.name
        self.assertEqual(self.in_cli(self.write_manifest())["error"], "manifest_inside_input")

    def test_checkout_is_not_a_place_for_approved_private_material(self):
        self.manifest = ENTRY.parents[2] / "hypothetical-approval.json"
        self.assertEqual(self.in_cli("a" * 64)["error"], "manifest_inside_checkout")

    def test_unknown_missing_or_duplicate_manifest_fields(self):
        missing = self.fixture["files"].pop("local_page_note")
        self.assertEqual(self.in_cli(self.write_manifest())["error"], "manifest_file_keys")
        self.fixture["files"]["local_page_note"] = missing
        self.fixture["unknown"] = "SYNTHETIC_MARKER"
        self.assertEqual(self.in_cli(self.write_manifest())["error"], "manifest_fields")
        del self.fixture["unknown"]
        self.write_manifest()
        raw = b'{"schema":"duplicate",' + self.manifest.read_bytes()[1:]
        self.manifest.write_bytes(raw)
        self.assertEqual(self.in_cli(v.digest(raw))["error"], "manifest_duplicate")

    def test_invalid_pin_bounds_and_logical_path_checks(self):
        known = self.fixture["files"]["source"].copy()
        for updates, error in (
            ({"bytes": True}, "manifest_pin"), ({"bytes": -1}, "manifest_pin"),
            ({"bytes": v.approved.MAX_PIN_BYTES + 1}, "manifest_pin"),
            ({"sha256": "0" * 64}, "manifest_pin"),
            ({"path": "../example.txt"}, "manifest_path"),
            ({"path": "https://example.invalid/data"}, "manifest_path"),
            ({"path": "nested/aux.txt"}, "manifest_path"),
            ({"path": "nested//example.txt"}, "manifest_path"),
            ({"path": "FIXTURE/SERVER.TXT"}, "manifest_duplicate_path"),
        ):
            with self.subTest(updates=updates):
                self.fixture["files"]["source"] = {**known, **updates}
                self.assertEqual(self.in_cli(self.write_manifest())["error"], error)

    def test_incomplete_or_wrong_count_note_marker(self):
        for marker in ("", "118 short", "119 项：仅合成测试，无历史业务数据。",
                       "118 项：仅合成测试，\n不接受多行片段。"):
            with self.subTest(marker=marker):
                self.fixture["page_summary_marker"] = marker
                self.assertEqual(self.in_cli(self.write_manifest())["error"], "manifest_page_summary")

    def test_exact_pin_only(self):
        expected = self.write_manifest()
        root, pins, _, _, _ = v.approved.load_manifest(self.candidate, self.manifest, expected)
        member = root / pins["source"][0]
        member.parent.mkdir()
        member.write_bytes(b"source")
        self.assertEqual(v.approved.pinned(root, pins["source"]), b"source")
        member.write_bytes(b"Source")
        self.assertEqual(self.in_cli(expected)["error"], "digest")


if __name__ == "__main__":
    unittest.main(verbosity=2)
