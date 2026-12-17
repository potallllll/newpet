"""Fixture-only checks; never use real identifiers, contact WeChat, or invoke npm."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verify_m53_offline_entries import ANCHORS, FixtureError, IDS, ROOT, TITLE

sys.path.insert(0, str(ROOT / "scripts"))
import miniapp_test_pair as pair  # noqa: E402

COMMIT = "a" * 40
TARGET = pair.target_config(None)
SYNTHETIC = IDS["synthetic"]


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")


def make_project(path, role):
    write(path / "project.config.json", {"projectname": TITLE[role], "appid": SYNTHETIC[role],
          "compileType": "miniprogram", "setting": {"urlCheck": True, "ignoreDevUnusedFiles": False}})
    write(path / "app.json", {"pages": ["pages/index/index"]})
    write(path / "app.js", "App({});")
    write(path / "common/vendor.js", "const api=" + json.dumps(pair.FIXTURE_API))
    home = path / "pages/index"
    write(home / "index.json", {"navigationBarTitleText": TITLE[role], "usingComponents": ANCHORS[role]})
    for ref in ANCHORS[role].values():
        write(home / (ref + ".json"), {"component": True})
    for entry in home.glob("*.json"):
        write(entry.with_suffix(".js"), "Page({});")
        write(entry.with_suffix(".wxml"), "<view/>")


class PairVerification(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "two apps"
        for role in pair.ROLES:
            make_project(self.root / role, role)
        self.index = self.root / "pair.json"
        self.index.write_bytes(pair.manifest(self.root, ROOT, COMMIT, TARGET))
        self.expected = sha256(self.index.read_bytes()).hexdigest()

    def verify(self):
        pair.verify(self.root, ROOT, COMMIT, TARGET, self.expected)

    def test_exact_pair_does_not_claim_release_or_serialize_settings(self):
        os.utime(self.root / "customer/app.js", (100000, 100000))
        self.verify()
        content = self.index.read_text(encoding="utf-8")
        data = json.loads(content)
        self.assertEqual(set(data["projects"]), set(pair.ROLES))
        self.assertEqual(data["source_commit"], COMMIT)
        self.assertIs(data["release_ready"], False)
        for value in [*SYNTHETIC.values(), pair.FIXTURE_API, "artifact_tree_sha256"]:
            self.assertNotIn(value, content)

    def test_other_source_or_profile(self):
        for commit, profile in [("b" * 40, TARGET), (COMMIT, ("integration", *TARGET[1:]))]:
            with self.subTest(commit=commit), self.assertRaisesRegex(FixtureError, "pair-changed"):
                pair.verify(self.root, ROOT, commit, profile, self.expected)

    def test_mutated_javascript_then_reissued_index_still_requires_external_digest(self):
        write(self.root / "staff/app.js", "App({changed:true});")
        with self.assertRaisesRegex(FixtureError, "pair-changed"):
            self.verify()
        self.index.write_bytes(pair.manifest(self.root, ROOT, COMMIT, TARGET))
        with self.assertRaisesRegex(FixtureError, "unexpected-pair-digest"):
            self.verify()

    def test_unexpected_index_claim_even_with_corresponding_digest(self):
        data = json.loads(self.index.read_bytes())
        write(self.index, {**data, "release_ready": True})
        self.expected = sha256(self.index.read_bytes()).hexdigest()
        with self.assertRaisesRegex(FixtureError, "pair-changed"):
            self.verify()

    def test_role_or_target_swap(self):
        make_project(self.root / "staff", "customer")
        with self.assertRaisesRegex(FixtureError, "not-the-requested-fixture"):
            self.verify()

    def test_vendor_must_contain_one_expected_compiled_api(self):
        for base in ("", json.dumps(pair.FIXTURE_API) * 2, json.dumps(pair.FIXTURE_API + "/")):
            with self.subTest(base=base), self.assertRaisesRegex(FixtureError, "unexpected-compiled-api-base"):
                write(self.root / "customer/common/vendor.js", "const x=" + base)
                self.verify()

    def test_extra_top_level_file(self):
        write(self.root / "targets.json", {})
        with self.assertRaisesRegex(FixtureError, "unexpected-pair-layout"):
            self.verify()

    def test_no_workstation_overrides_or_unexpected_file_types(self):
        for name in (".env", ".hidden.json", "pages/Project.private.config.json", "app.js.map"):
            with self.subTest(name=name), self.assertRaisesRegex(FixtureError, "unexpected-native-file"):
                write(self.root / "staff" / name, "test")
                self.verify()
            (self.root / "staff" / name).unlink()

    def test_no_hard_link(self):
        (self.root / "staff/extra.js").hardlink_to(self.root / "customer/app.js")
        with self.assertRaisesRegex(FixtureError, "unexpected-native-file"):
            self.verify()

    def test_no_unresolved_build_environment(self):
        for flag in ("VITE_ROOT_DIR", "VITE_NEWPET_LOCAL_REFUND_POSTING"):
            with self.subTest(flag=flag), self.assertRaisesRegex(FixtureError, "unresolved-build-environment"):
                write(self.root / "staff/app.js", flag)
                self.verify()


class TargetAndBuild(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / "target.json"
        self.settings = {"auth_environment": "integration", "mock_auth_enabled": False,
                         "appids": SYNTHETIC, "api_base": pair.FIXTURE_API}
        self.env = {key: SYNTHETIC[role] for role, key in pair.APP_VARS.items()}
        self.env["VITE_NEWPET_API_BASE"] = pair.FIXTURE_API
        self.args = argparse.Namespace(action="build", target=None, directory=self.target.parent / "pair")

    def test_no_inherited_local_or_override_flags(self):
        with patch.dict(os.environ, {"VITE_TEST": "skip", "UNI_OUTPUT_DIR": "skip",
                                     "VITE_NEWPET_LOCAL_SETTLEMENT_POSTING": "true",
                                     "NODE_OPTIONS": "skip", "NEWPET_TEST_STAFF_APPID": "skip"}):
            env = pair.build_env(self.target.parent, *TARGET[1:])
        self.assertEqual(env["NEWPET_TEST_PAIR_BUILD"], "1")
        self.assertFalse(set(env) & {"VITE_TEST", "UNI_OUTPUT_DIR", "NODE_OPTIONS"})
        self.assertTrue(all(env[k] == v for k, v in self.env.items()))
        for flag in pair.LOCAL_FLAGS:
            self.assertEqual(env["VITE_NEWPET_LOCAL_" + flag], "false")

    def test_offline_compiler_suppresses_uni_update_probe(self):
        for inherited in ({}, {"CI": ""}, {"CI": "from-parent"}):
            with self.subTest(inherited=inherited), patch.dict(os.environ, inherited, clear=True):
                env = pair.build_env(self.target.parent, *TARGET[1:])
                self.assertEqual(env.get("CI"), "true")
                self.assertEqual(env["npm_config_offline"], "true")

    def test_no_implicit_production_mock_or_extra_settings(self):
        for change in ({"auth_environment": "production"}, {"mock_auth_enabled": True},
                       {"mock_auth_enabled": 0}, {"unrecognized": "never-allowed"}):
            write(self.target, {**self.settings, **change})
            with self.subTest(change=change), self.assertRaisesRegex(FixtureError, "expected-integration"):
                pair.target_config(self.target)

    def test_duplicate_keys(self):
        write(self.target, '{"auth_environment":"integration","auth_environment":"production"}')
        with self.assertRaisesRegex(FixtureError, "duplicate-json"):
            pair.target_config(self.target)

    def test_roles_required_and_distinct(self):
        for appids in [IDS["placeholder"], {}, {**SYNTHETIC, "customer": SYNTHETIC["staff"]}]:
            with self.subTest(appids=appids), self.assertRaises(pair.GateError):
                write(self.target, {**self.settings, "appids": appids})
                pair.target_config(self.target)

    def test_independent_settings_must_match_before_rejecting_fixtures(self):
        write(self.target, self.settings)
        with patch.dict(os.environ, self.env):
            with self.assertRaisesRegex(FixtureError, "synthetic-id-not-allowed"):
                pair.target_config(self.target)
            for key in self.env:
                with patch.dict(os.environ, {key: "mismatch"}), self.assertRaisesRegex(
                        FixtureError, "test-settings-differ"):
                    pair.target_config(self.target)

    def test_no_fixture_host_loopback_http_or_malformed_path(self):
        for value in [pair.FIXTURE_API, "http://127.0.0.1:8080/api/v1", "https://127.0.0.1/api/v1",
                      "https://localhost/api/v1", pair.FIXTURE_API + "?query", None, []]:
            with self.subTest(value=value), self.assertRaisesRegex(FixtureError, "expected-https"):
                pair.validate_api(value)

    def test_existing_output_is_not_replaced(self):
        write(self.args.directory / "original", "unchanged")
        with patch.object(pair, "source_commit", return_value=COMMIT), self.assertRaisesRegex(
                FixtureError, "output-already-exists"):
            pair.prepare(self.args)
        self.assertEqual((self.args.directory / "original").read_bytes(), b"unchanged")

    def test_build_failure_does_not_publish_one_side(self):
        def fail(work, out, *settings):
            make_project(out / "customer", "customer")
            raise FixtureError("compile-failed")

        with patch.object(pair, "source_commit", return_value=COMMIT), patch.object(pair, "export_inputs"), \
                patch.object(pair, "compile_pair", side_effect=fail), self.assertRaisesRegex(
                    FixtureError, "compile-failed"):
            pair.prepare(self.args)
        self.assertEqual(list(self.args.directory.parent.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
