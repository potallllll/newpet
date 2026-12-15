"""Exercise the launch gate with mock bundles and a fake Java process. No provider I/O."""
import argparse
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_server_test_bundle import application, archive, environment
import launch_server_test as launch
import package_server_test as server


class TestLaunch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rev = server.git("rev-parse", "HEAD").decode().strip()
        cls.resources = {p: server.git("show", cls.rev + ":backend/src/main/resources/" + p)
                         for p in server.RESOURCES}
        files = application(cls.resources)
        cls.old_jar = archive(files)
        files.update({f"BOOT-INF/classes/com/newpet/{name}.class": bytes.fromhex("cafebabe00000041")
                      for name in launch.ROLE_CLASSES})
        cls.jar = archive(files)

    def setUp(self):
        directory = TemporaryDirectory(prefix="newpet-launch-fixture-")
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name).resolve()
        self.bundle = self.work / "delivery.zip"
        self.args = argparse.Namespace(role="integration-api", revision=self.rev, bundle=self.bundle,
                                       sha256=None, jar_sha256=None, launch=False)
        self.write_bundle(self.jar)
        self.home = self.work / "trusted-java-home"
        (self.home / "bin").mkdir(parents=True)
        (self.home / "release").write_text('JAVA_VERSION="21.0.13.1"\n', encoding="ascii")
        self.fake = self.home / "bin" / ("java.exe" if os.name == "nt" else "java")
        self.fake.write_bytes(b"fake implementation, never executed\n")
        self.fake.chmod(0o700)
        (self.work / "Temp").mkdir()
        self.env = {**server.tool_environment(), **environment(), "JAVA_HOME": str(self.home),
                    "LOCALAPPDATA": str(self.work), "UNRELATED_SECRET": "fixture-unrelated-private"}
        self.spawn = self.enterContext(patch.object(launch.subprocess, "run"))
        # check_output (which calls run) remains real for Git; Java uses the harmless double.
        self.spawn.side_effect = self.run_checked

    def write_bundle(self, jar):
        pack = server.pack(jar, server.plan(self.rev, jar, self.resources))
        self.bundle.write_bytes(pack)
        self.args.sha256 = server.digest(pack)
        self.args.jar_sha256 = server.digest(jar)

    def run_checked(self, args, **kwargs):
        # No real process can run except the allowlisted read-only Git checks.
        if args[0] == "git":
            return REAL_RUN(args, **kwargs)
        self.assertEqual(Path(args[0]), self.fake)
        self.assertIn("-jar", args)
        self.assertEqual(args[-1], "--spring.config.location=classpath:/application.yml")
        self.assertEqual(len(args), 5)
        cwd = kwargs["cwd"]
        self.assertNotEqual(cwd, self.work)
        self.assertFalse(cwd.is_relative_to(server.ROOT))
        self.assertEqual(args[1], f"-Djava.io.tmpdir={cwd}")
        generated_jar = Path(args[3])
        self.assertEqual(generated_jar, cwd / "server.jar")
        self.assertEqual(generated_jar.read_bytes(), self.jar)
        self.assertEqual(list(cwd.iterdir()), [generated_jar])
        self.assertFalse(set(kwargs["env"]) & {"PATH", "UNRELATED_SECRET", "JAVA_HOME", "TMP", "TEMP"})
        for stream in ("stdin", "stdout", "stderr"):
            self.assertEqual(kwargs[stream], subprocess.DEVNULL)
        self.launched = (cwd, kwargs["env"])
        return subprocess.CompletedProcess(args, 0)

    def reject_without_java(self, **overrides):
        with self.assertRaises((server.Rejected, FileNotFoundError)):
            launch.checked_launch(self.args, {**self.env, **overrides})
        self.assertFalse(any(c.args[0][0] != "git" for c in self.spawn.call_args_list))

    def test_missing_entire_environment_cannot_even_read_artifacts(self):
        self.args.launch = True
        with patch.object(server, "checked_resources") as inputs, self.assertRaisesRegex(
                server.Rejected, "integration switches"):
            launch.checked_launch(self.args, {})
        inputs.assert_not_called()
        self.spawn.assert_not_called()

    def test_each_required_role_or_scope_flag_is_mandatory(self):
        self.args.launch = True
        for key in (*server.FIXED, *server.REQUIRED):
            with self.subTest(key=key), self.assertRaises(server.Rejected):
                launch.checked_launch(self.args, {k: v for k, v in self.env.items() if k != key})
        self.spawn.assert_not_called()

    def test_override_and_conflicting_modes_stop_before_launch(self):
        self.args.launch = True
        for key, val in (
            ("SPRING_PROFILES_ACTIVE", "local"), ("NEWPET_TEST_ROLE", "integration-worker"),
            ("NEWPET_TEST_WORKER_ENABLED", "true"), ("SPRING_FLYWAY_ENABLED", "true"),
            ("SPRING_MAIN_WEB_APPLICATION_TYPE", "none"), ("SPRING_CONFIG_LOCATION", "other"),
            ("spring.config.additional-location", "other"), ("SERVER_PORT", "8099"),
            ("LOADER_PATH", "other"), ("NEWPET_MOCK_AUTH_ENABLED", "true"),
            ("NEWPET_LOCAL_REFUND_POSTING", "true"), ("MANAGEMENT_SERVER_PORT", "8099"),
            ("NEWPET_DB_PASSWORD", "fixture\nprivate"), ("JAVA_TOOL_OPTIONS", "fixture-private"),
            ("JDK_JAVA_OPTIONS", "fixture-private"),
        ):
            with self.subTest(key=key):
                self.reject_without_java(**{key: val})
        self.spawn.assert_not_called()

    def test_check_only_never_spawns_java_even_with_valid_gate_inputs(self):
        output, code = launch.checked_launch(self.args, self.env)
        self.assertEqual(code, 0)
        self.assertEqual(output["status"], "checked_only")
        self.assertFalse(output["process_started"])
        self.assertFalse(output["readiness_verified"])
        self.assertFalse(hasattr(self, "launched"))
        self.assertTrue(all(c.args[0][0] == "git" for c in self.spawn.call_args_list))

    def test_api_explicit_launch_only_passes_api_allowlist_and_cleans_temporary_copy(self):
        self.args.launch = True
        output, code = launch.checked_launch(self.args, self.env)
        self.assertEqual(code, 0)
        self.assertEqual(output["status"], "process_exited")
        self.assertTrue(output["process_started"])
        self.assertFalse(output["release_ready"])
        path, child = self.launched
        expected = server.check_environment(self.env)
        self.assertEqual({k: v for k, v in child.items() if k != "SystemRoot"}, expected)
        self.assertFalse(path.exists())
        self.assertTrue(self.bundle.exists())

    def test_worker_uses_no_app_credentials_or_api_listen_port(self):
        self.args.launch = True
        self.args.role = "integration-worker"
        env = {k: v for k, v in self.env.items() if k not in server.API_ONLY}
        env.update(NEWPET_TEST_ROLE="integration-worker", NEWPET_TEST_WORKER_ENABLED="true")
        result, code = launch.checked_launch(self.args, env)
        self.assertEqual(code, 0)
        self.assertEqual(result["role"], "integration-worker")
        self.assertTrue(result["process_started"])
        self.assertFalse(set(self.launched[1]).intersection(server.API_ONLY))
        self.assertEqual(self.launched[1]["SPRING_FLYWAY_ENABLED"], "false")
        self.assertEqual(self.launched[1]["SPRING_SQL_INIT_MODE"], "never")

    def test_zip_and_jar_digests_independently_required(self):
        self.args.launch = True
        expected = self.args.sha256, self.args.jar_sha256
        for sha, jar_sha in (("0" * 64, expected[1]), (expected[0], "0" * 64), ("short", expected[1])):
            self.args.sha256, self.args.jar_sha256 = sha, jar_sha
            self.reject_without_java()
        self.args.sha256, self.args.jar_sha256 = expected
        with self.bundle.open("ab") as f:
            f.write(b"edited")
        self.reject_without_java()

    def test_old_bare_style_server_bundle_rejected_even_if_its_digests_match(self):
        self.args.launch = True
        self.write_bundle(self.old_jar)
        with self.assertRaisesRegex(server.Rejected, "missing integration role code"):
            launch.checked_launch(self.args, self.env)
        self.assertFalse(hasattr(self, "launched"))

    def test_revision_and_source_drift_rejected(self):
        self.args.launch = True
        self.args.revision = "f" * 40
        self.reject_without_java()
        self.args.revision = self.rev
        real_git = server.git

        def different_source(*args):
            data = real_git(*args)
            if args == ("show", self.rev + ":scripts/launch_server_test.py"):
                return data + b"\n# other script contents\n"
            return data

        with patch.object(server, "git", side_effect=different_source), self.assertRaisesRegex(
                server.Rejected, "working tool mismatch"):
            launch.checked_launch(self.args, self.env)
        self.assertFalse(hasattr(self, "launched"))

    def test_unsafe_artifact_paths_are_refused(self):
        self.args.launch = True
        folder = self.work / "folder.zip"
        folder.mkdir()
        for variant in (folder, folder / ".." / self.bundle.name, server.ROOT / "package.json", self.fake):
            with self.subTest(path=variant.name):
                self.args.bundle = variant
                self.reject_without_java()

    def test_checkout_paths_are_not_used_as_bundle_or_scratch(self):
        with patch.object(server, "ROOT", self.work), self.assertRaisesRegex(
                server.Rejected, "expected an external local path"):
            launch.local_path(self.bundle)
        with patch.object(server, "ROOT", self.work), self.assertRaisesRegex(
                server.Rejected, "expected an external local path"):
            launch.local_path(self.work / "Temp", directory=True)
        self.spawn.assert_not_called()

    def test_invalid_java_metadata_is_rejected_without_invocation(self):
        self.args.launch = True
        self.reject_without_java(JAVA_HOME="")
        for metadata in ('JAVA_VERSION="22.0.1"\n', 'JAVA_VERSION="21.0.1"\nJAVA_VERSION="17"\n'):
            (self.home / "release").write_text(metadata, encoding="ascii")
            self.reject_without_java()

    def test_child_error_does_not_claim_readiness(self):
        self.args.launch = True

        def rejected(args, **kwargs):
            result = self.run_checked(args, **kwargs)
            if args[0] == "git":
                return result
            return subprocess.CompletedProcess(result.args, 19, stderr=b"fixture-private-log")

        self.spawn.side_effect = rejected
        result, code = launch.checked_launch(self.args, self.env)
        self.assertEqual(code, 1)
        self.assertEqual(result["process_exit_code"], 19)
        self.assertFalse(result["readiness_verified"])
        self.assertNotIn("fixture-private-log", json.dumps(result))
        self.assertFalse(self.launched[0].exists())

    def test_process_start_error_is_sanitized_and_cleans_up(self):
        def no_process(args, **kwargs):
            result = self.run_checked(args, **kwargs)
            if args[0] == "git":
                return result
            raise OSError("fixture-private-process-error")

        self.spawn.side_effect = no_process
        stdout, stderr = StringIO(), StringIO()
        with patch.dict(os.environ, self.env, clear=True), redirect_stdout(stdout), redirect_stderr(stderr):
            code = launch.main(self.command_line() + ["--launch"])
        self.assertEqual(code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue().strip(),
                         "Integration launch rejected: invalid local input or process failure")
        self.assertFalse(self.launched[0].exists())

    def test_cli_rejects_unknown_output_options_and_duplicate_scope_without_leaking_values(self):
        for extra in (["--output", "fixture-private-path"], ["--spring.profiles.active=fixture-private-profile"],
                      ["--role", "integration-worker"], ["--sha256", "fixture-private-hash"]):
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = launch.main(self.command_line() + extra)
            self.assertEqual(code, 1)
            self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(stderr.getvalue().strip(), "Integration launch rejected: invalid launch arguments")
        self.spawn.assert_not_called()

    def command_line(self):
        return ["--role", self.args.role, "--revision", self.args.revision, "--bundle", str(self.bundle),
                "--sha256", self.args.sha256, "--jar-sha256", self.args.jar_sha256]

    def test_isolated_cli_check_with_harmless_fixture_and_default_no_launch(self):
        cli = [sys.executable, "-I", "-B", launch.__file__, *self.command_line()]
        result = REAL_RUN(cli, env=self.env, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "checked_only")
        self.assertEqual(result.stderr, b"")
        self.assertNotIn(b"fixture", result.stdout)

        # Even an explicit --launch request without its dedicated role/environment fails
        # without starting the fixture binary; the checked bundle cannot supply defaults.
        result = REAL_RUN(cli + ["--launch"], env=server.tool_environment(), capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(result.stderr.strip(), b"Integration launch rejected: integration switches")


REAL_RUN = subprocess.run

if __name__ == "__main__":
    unittest.main()
