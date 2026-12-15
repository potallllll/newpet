"""Hermetic bundle checks. No real accounts, Maven, Java execution, DB or network."""
import base64
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import package_server_test as server  # noqa: E402


def archive(entries):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as z:
        for key, value in entries.items():
            z.writestr(key, value)
    return buffer.getvalue()


def application(resources):
    manifest = ("Main-Class: org.springframework.boot.loader.launch.JarLauncher\r\n"
                "Start-Class: com.newpet.NewPetApplication\r\n"
                "Build-Jdk-Spec: 21\r\nSpring-Boot-Version: 3.5.16\r\n\r\n")
    files = {"META-INF/MANIFEST.MF": manifest,
             "org/springframework/boot/loader/launch/JarLauncher.class": bytes.fromhex("cafebabe0000003d")}
    for name, content in resources.items():
        files["BOOT-INF/classes/" + name] = content
    for name in ("NewPetApplication", "auth/Secrets", "auth/SyntheticAuthGuard", "auth/WeChat"):
        files["BOOT-INF/classes/com/newpet/" + name + ".class"] = bytes.fromhex("cafebabe00000041")
    for lib, entry in server.DRIVERS.items():
        files[f"BOOT-INF/lib/{lib}-1.2.jar"] = archive({entry: bytes.fromhex("cafebabe0000003d")})
    return files


def environment():
    # Context-only placeholders accepted for syntax tests. Never valid test credentials.
    return {
        "SPRING_PROFILES_ACTIVE": "integration", "NEWPET_AUTH_ENVIRONMENT": "integration",
        "NEWPET_TEST_ROLE": "integration-api", "NEWPET_TEST_WORKER_ENABLED": "false",
        "NEWPET_MOCK_AUTH_ENABLED": "false", "NEWPET_BIND_ADDRESS": "127.0.0.1",
        "SPRING_FLYWAY_ENABLED": "false", "SPRING_SQL_INIT_MODE": "never",
        "SPRING_DATA_REDIS_SSL_ENABLED": "true", "SPRING_DATA_REDIS_USERNAME": "fixture",
        "SPRING_DATA_REDIS_PASSWORD": "synthetic-redis-private",
        "NEWPET_DB_URL": ("jdbc:mysql://db.fixture.invalid:3306/newpet_qa?connectionTimeZone=UTC"
                          "&forceConnectionTimeZoneToSession=true&sslMode=VERIFY_IDENTITY"),
        "NEWPET_DB_USER": "fixture", "NEWPET_DB_PASSWORD": "synthetic-db-private",
        "NEWPET_REDIS_HOST": "redis.fixture.invalid", "NEWPET_REDIS_PORT": "6380",
        "NEWPET_AUTH_KEY": base64.b64encode(bytes(range(1, 33))).decode(),
        "NEWPET_SESSION_EPOCH": base64.b64encode(bytes(range(33, 49))).decode(),
        "NEWPET_TEST_CUSTOMER_APPID": "wxaaaaaaaaaaaaaaaa",
        "NEWPET_TEST_STAFF_APPID": "wxbbbbbbbbbbbbbbbb",
        "NEWPET_CUSTOMER_APP_SECRET": "synthetic-customer-private",
        "NEWPET_STAFF_APP_SECRET": "synthetic-staff-private", "NEWPET_BACKEND_PORT": "8080",
    }


class ServerBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.head = server.git("rev-parse", "HEAD").decode().strip()
        cls.resources = {f: server.git("show", "HEAD:backend/src/main/resources/" + f)
                         for f in server.RESOURCES}
        cls.jar = archive(application(cls.resources))
        cls.plan = server.plan(cls.head, cls.jar, cls.resources)
        cls.bundle = server.pack(cls.jar, cls.plan)
        cls.expected = sha256(cls.bundle).hexdigest()

    def check(self, data):
        return server.verify(data, server.digest(data), self.head, self.resources)

    def test_expected_files_are_reproducible_and_remain_on_hold(self):
        self.assertEqual(self.bundle, server.pack(self.jar, self.plan))
        self.assertEqual(self.check(self.bundle), self.jar)
        with ZipFile(io.BytesIO(self.bundle)) as z:
            self.assertEqual(z.namelist(), ["server.jar", "server-test-plan.json"])
            plan = json.loads(z.read("server-test-plan.json"))
        self.assertEqual(plan["source_revision"], self.head)
        self.assertEqual(plan["server_jar_sha256"], sha256(self.jar).hexdigest())
        self.assertEqual(plan["required_settings"]["SPRING_FLYWAY_ENABLED"], "false")
        self.assertIn("api_worker_isolation", plan["pending"])
        self.assertFalse(plan["service_started"] or plan["release_ready"] or plan["deployment_authorized"])
        self.assertNotIn(b"synthetic-", self.bundle)

    def test_external_digest_and_revision_are_both_required(self):
        with self.assertRaises(server.Rejected):
            server.verify(self.bundle, "0" * 64, self.head, self.resources)
        with self.assertRaises(server.Rejected):
            server.verify(self.bundle, self.expected, "a" * 40, self.resources)

    def test_candidate_cannot_turn_itself_into_a_release(self):
        plan = json.loads(self.plan)
        for key in ("release_ready", "deployment_authorized", "service_started"):
            with self.subTest(key=key), self.assertRaises(server.Rejected):
                self.check(server.pack(self.jar, server.canonical({**plan, key: True})))

    def test_changed_config_or_migration_rejected(self):
        for path in self.resources:
            entries = application(self.resources)
            entries["BOOT-INF/classes/" + path] += b"\n"
            with self.subTest(path=path), self.assertRaises(server.Rejected):
                server.check_jar(archive(entries), self.resources)

    def test_additional_jar_resources_rejected(self):
        for name in ("BOOT-INF/classes/application-local.yml", "BOOT-INF/classes/db/migration/V004__new.sql",
                     "BOOT-INF/classes/.env", "config/private.properties"):
            with self.subTest(path=name), self.assertRaises(server.Rejected):
                server.check_jar(archive({**application(self.resources), name: b"extra"}), self.resources)

    def test_wrong_boot_launcher_jdk_and_driver_rejected(self):
        for replace in ("NewPetApplication", "Build-Jdk-Spec: 21", "JarLauncher", "Spring-Boot-Version: 3.5.16"):
            files = application(self.resources)
            key = "META-INF/MANIFEST.MF"
            files[key] = files[key].replace(replace, "other")
            with self.subTest(field=replace), self.assertRaises(server.Rejected):
                server.check_jar(archive(files), self.resources)
        for path in ("org/springframework/boot/loader/launch/JarLauncher.class",
                     "BOOT-INF/lib/mysql-connector-j-1.2.jar"):
            files = application(self.resources)
            del files[path]
            with self.subTest(path=path), self.assertRaises(server.Rejected):
                server.check_jar(archive(files), self.resources)

    def test_duplicate_or_empty_runtime_dependency_rejected(self):
        for key in ("BOOT-INF/lib/lettuce-core-1.2.jar", "BOOT-INF/lib/lettuce-core-1.3.jar"):
            files = {**application(self.resources), key: archive({"readme": "no classes"})}
            with self.subTest(path=key), self.assertRaises(server.Rejected):
                server.check_jar(archive(files), self.resources)

    def test_added_duplicate_or_ambiguous_archive_entries_rejected(self):
        for name in ("server.jar", "SERVER.jar", "debug.log", "../server.jar", "server.jar:alt"):
            data = io.BytesIO(self.bundle)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with ZipFile(data, "a") as z:
                    z.writestr(name, "extra")
            with self.subTest(name=name), self.assertRaises(server.Rejected):
                self.check(data.getvalue())

    def test_no_candidate_for_build_failure_or_preexisting_output(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "candidate.zip"
            argv = ["tool", "--revision", self.head, "pack", "--output", str(out)]
            with patch.object(sys, "argv", argv):
                with patch.object(server, "build", side_effect=server.Rejected("build")):
                    with self.assertRaises(server.Rejected):
                        server.main()
                self.assertFalse(out.exists())
                out.write_bytes(b"existing")
                with patch.object(server, "build") as build:
                    with self.assertRaises(server.Rejected):
                        server.main()
                    build.assert_not_called()
                self.assertEqual(out.read_bytes(), b"existing")

    def test_config_complete_and_each_required_input_missing(self):
        valid = environment()
        server.check_environment(valid)
        for key in valid:
            with self.subTest(key=key), self.assertRaises(server.Rejected):
                server.check_environment({k: v for k, v in valid.items() if k != key})

    def test_misconfiguration_fails_closed(self):
        env = environment()
        for key, value in [
            ("NEWPET_AUTH_ENVIRONMENT", "production"), ("SPRING_PROFILES_ACTIVE", "integration,local"),
            ("NEWPET_TEST_ROLE", "integration-worker"), ("NEWPET_TEST_WORKER_ENABLED", "true"),
            ("NEWPET_REDIS_HOST", "127.0.0.1"), ("NEWPET_DB_URL", env["NEWPET_DB_URL"].replace(
                "db.fixture.invalid", "127.0.0.1")),
            ("NEWPET_MOCK_AUTH_ENABLED", "true"), ("NEWPET_BIND_ADDRESS", "0.0.0.0"),
            ("SPRING_FLYWAY_ENABLED", "true"), ("SPRING_SQL_INIT_MODE", "always"),
            ("SPRING_DATA_REDIS_SSL_ENABLED", "false"), ("NEWPET_REDIS_PORT", "0"),
            ("NEWPET_BACKEND_PORT", "65536"), ("NEWPET_DB_USER", "root"),
            ("NEWPET_DB_URL", env["NEWPET_DB_URL"].replace("UTC", "LOCAL")),
            ("NEWPET_DB_URL", env["NEWPET_DB_URL"] + "&sslMode=DISABLED"),
            ("NEWPET_TEST_CUSTOMER_APPID", "YOUR_CUSTOMER_APPID"),
            ("NEWPET_TEST_STAFF_APPID", env["NEWPET_TEST_CUSTOMER_APPID"]),
            ("NEWPET_STAFF_APP_SECRET", env["NEWPET_CUSTOMER_APP_SECRET"]),
            ("NEWPET_AUTH_KEY", "not base64"), ("NEWPET_SESSION_EPOCH", env["NEWPET_AUTH_KEY"]),
            ("NEWPET_LOCAL_SUPPLEMENT_POSTING", "true"), ("NEWPET_STAFF_APPID", "wx0000000000000004"),
            ("SPRING_APPLICATION_JSON", "{}"), ("JAVA_TOOL_OPTIONS", "-Xmx64m"),
            ("MANAGEMENT_ENDPOINTS_WEB_EXPOSURE_INCLUDE", "*"), ("SERVER_ADDRESS", "other"),
        ]:
            with self.subTest(key=key), self.assertRaises(server.Rejected):
                server.check_environment({**env, key: value})

    def test_real_tier_appids_match_miniapp_shape_and_exclude_known_synthetic_ids(self):
        from check_miniapp_release import APPID
        from verify_m53_offline_entries import IDS
        from verify_release_guard import CUSTOMER, STAFF, TEST

        self.assertEqual(server.APPID.pattern, APPID.pattern)
        self.assertEqual(server.SYNTHETIC_APPIDS, {*IDS["synthetic"].values(), CUSTOMER, STAFF, TEST})
        for fixture in (*server.SYNTHETIC_APPIDS, "wxAAAAAAAAAAAAAAAA"):
            for key in ("NEWPET_TEST_CUSTOMER_APPID", "NEWPET_TEST_STAFF_APPID"):
                with self.subTest(key=key, value=fixture), self.assertRaisesRegex(
                        server.Rejected, "test AppID mapping"):
                    server.check_environment({**environment(), key: fixture})

    def test_worker_requires_distinct_opt_in_and_never_loads_api_only_inputs(self):
        sample = {k: v for k, v in environment().items() if k not in server.API_ONLY}
        worker = {**sample, "NEWPET_TEST_ROLE": "integration-worker", "NEWPET_TEST_WORKER_ENABLED": "true"}
        self.assertEqual(server.check_environment(worker, "integration-worker"), worker)
        for override in ({**environment(), **worker}, sample, {**worker, "NEWPET_TEST_WORKER_ENABLED": "false"}):
            with self.assertRaises(server.Rejected):
                server.check_environment(override, "integration-worker")
        with self.assertRaises(server.Rejected):
            server.check_environment(worker)

    def test_sensitive_settings_dont_reach_subprocesses(self):
        with patch.dict(os.environ, environment()):
            self.assertFalse(set(server.tool_environment()) & set(environment()))

    def test_cli_never_prints_inputs_and_environment_check_is_opt_in(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "server.zip"
            file.write_bytes(self.bundle)
            cmd = [sys.executable, "-B", str(Path(server.__file__)), "--revision", self.head,
                   "verify", "--bundle", str(file), "--sha256", self.expected]
            valid = {**server.tool_environment(), **environment()}
            invalid = {**valid, "NEWPET_AUTH_KEY": "synthetic-bad-private"}
            for args, env, status, marker in [
                ([], invalid, 0, "not_checked"),
                (["--check-env"], valid, 0, "matched"),
                (["--check-env"], invalid, 1, None),
            ]:
                run = subprocess.run(cmd + args, env=env, capture_output=True, timeout=30)
                self.assertEqual(run.returncode, status, run.stderr)
                for forbidden in (b"synthetic-", b"fixture.invalid", b"wxaaaa", b"wxbbbb", b"Traceback"):
                    self.assertNotIn(forbidden, run.stdout + run.stderr)
                if marker:
                    self.assertEqual(json.loads(run.stdout)["environment_shape"], marker)
                else:
                    self.assertEqual(run.stdout, b"")
                    self.assertIn(b"rejected", run.stderr)


if __name__ == "__main__":
    unittest.main()
