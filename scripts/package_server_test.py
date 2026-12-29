"""Build or re-check a NewPet server test candidate. Never starts the application."""
import argparse
import base64
import binascii
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import zlib
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_STORED


ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 128 * 1024 * 1024
RESOURCES = (
    "application.yml",
    "wechat/development-appids.json",
    "db/migration/V001__newpet_batch_a_core.sql",
    "db/migration/V002__newpet_batch_a_runtime_foundations.sql",
    "db/migration/V003__settlement_receivable_fact.sql",
    "db/migration/V004__unified_wechat_issuer.sql",
    "db/migration/V005__restricted_wechat_identity_session.sql",
    "db/migration/V006__customer_self_reported_mobile.sql",
    "db/migration/V007__verified_store_coordinates.sql",
)
FIXED = {
    "SPRING_PROFILES_ACTIVE": "integration",
    "NEWPET_AUTH_ENVIRONMENT": "integration",
    "NEWPET_TEST_ROLE": "integration-api",
    "NEWPET_TEST_WORKER_ENABLED": "false",
    "NEWPET_MOCK_AUTH_ENABLED": "false",
    "NEWPET_BIND_ADDRESS": "127.0.0.1",
    "SPRING_FLYWAY_ENABLED": "false",
    "SPRING_SQL_INIT_MODE": "never",
    "SPRING_DATA_REDIS_SSL_ENABLED": "true",
}
COMMON_REQUIRED = (
    "NEWPET_DB_URL", "NEWPET_DB_USER", "NEWPET_DB_PASSWORD",
    "NEWPET_REDIS_HOST", "NEWPET_REDIS_PORT", "SPRING_DATA_REDIS_USERNAME",
    "SPRING_DATA_REDIS_PASSWORD", "NEWPET_AUTH_KEY", "NEWPET_SESSION_EPOCH",
)
API_ONLY = (
    "NEWPET_TEST_APPID", "NEWPET_TEST_APP_SECRET", "NEWPET_BACKEND_PORT",
)
REQUIRED = COMMON_REQUIRED + API_ONLY
APPID = re.compile(r"wx[0-9a-f]{16}", re.ASCII)
# Same known fixtures excluded by miniapp_test_pair.py. Tests pin both source sets.
SYNTHETIC_APPIDS = frozenset({
    "wx0000000000000001", "wx0000000000000002", "wx0000000000000003",
    "wx7100000000000011", "wx7200000000000022",
})
HOST = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
DNS = rf"(?:{HOST}\.)+[a-zA-Z](?:[a-zA-Z0-9-]{{0,61}}[a-zA-Z0-9])?"
JDBC = re.compile(
    rf"jdbc:mysql://{DNS}:([0-9]{{1,5}})/([a-zA-Z0-9_]+)"
    r"\?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true&sslMode=VERIFY_IDENTITY"
)
DRIVERS = {
    "spring-boot": "org/springframework/boot/SpringApplication.class",
    "spring-boot-actuator": "org/springframework/boot/actuate/health/HealthEndpoint.class",
    "mysql-connector-j": "com/mysql/cj/jdbc/Driver.class",
    "lettuce-core": "io/lettuce/core/RedisClient.class",
    "flyway-core": "org/flywaydb/core/Flyway.class",
    "flyway-mysql": "org/flywaydb/database/mysql/MySQLDatabase.class",
}


class Rejected(Exception):
    """Only constant messages may reach the console."""


def require(ok, message):
    if not ok:
        raise Rejected(message)


def check_environment(env, role="integration-api"):
    """Validate explicit inputs; return only settings needed by the selected child role."""
    require(role in ("integration-api", "integration-worker"), "unsupported integration role")
    api = role == "integration-api"
    fixed = FIXED if api else {
        **FIXED, "NEWPET_TEST_ROLE": "integration-worker", "NEWPET_TEST_WORKER_ENABLED": "true",
    }
    required = REQUIRED if api else COMMON_REQUIRED
    require(all(env.get(k) == v for k, v in fixed.items()), "integration switches")
    require(all(env.get(k, "").strip() for k in required), "missing input")
    require(all(not any(token in env[k] for token in ("${", "\r", "\n", "\0"))
                for k in required), "ambiguous input")
    allowed = fixed.keys() | set(required)
    for k in env:
        name = k.upper().replace(".", "_").replace("-", "_")
        if name.startswith(("NEWPET_", "SPRING_", "SERVER_", "MANAGEMENT_", "LOADER_")):
            require(k in allowed, "unexpected override")
        require(name not in {"JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS",
                             "JAVA_OPTS", "CLASSPATH"},
                "unexpected JVM options")
    jdbc = JDBC.fullmatch(env["NEWPET_DB_URL"])
    require(jdbc and 1 <= int(jdbc[1]) <= 65535 and jdbc[2].lower() != "newpet_dev",
            "JDBC profile")
    require(env["NEWPET_DB_USER"].strip().lower() not in {"root", "newpet_dev"}, "DB user")
    require(re.fullmatch(DNS, env["NEWPET_REDIS_HOST"]), "Redis host")
    for key in (("NEWPET_REDIS_PORT", "NEWPET_BACKEND_PORT") if api else ("NEWPET_REDIS_PORT",)):
        require(re.fullmatch(r"[0-9]{1,5}", env[key]) and 1 <= int(env[key]) <= 65535, "port")
    for key, n in (("NEWPET_AUTH_KEY", 32), ("NEWPET_SESSION_EPOCH", 16)):
        try:
            raw = base64.b64decode(env[key], validate=True)
        except (binascii.Error, ValueError):
            raise Rejected("key or epoch encoding") from None
        require(len(raw) == n and len(set(raw)) > 1
                and base64.b64encode(raw).decode("ascii") == env[key], "key or epoch shape")
    if api:
        app = env["NEWPET_TEST_APPID"]
        require(APPID.fullmatch(app) and app not in SYNTHETIC_APPIDS, "test AppID")
    return {k: env[k] for k in sorted(allowed)}


def digest(data):
    return sha256(data).hexdigest()


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode("ascii")


def read_bounded(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    require(0 < len(data) <= MAX_BYTES, "artifact size")
    return data


def archive_files(z):
    members = z.infolist()
    require(len(members) <= 5000 and sum(i.file_size for i in members) <= MAX_BYTES,
            "archive limits")
    names = set()
    for info in members:
        path = PurePosixPath(info.filename)
        require(path.parts and not path.is_absolute() and ".." not in path.parts
                and path.as_posix() == info.filename.removesuffix("/")
                and "\\" not in info.filename and ":" not in info.filename
                and info.filename == info.orig_filename and not stat.S_ISLNK(info.external_attr >> 16)
                and info.filename.casefold() not in names, "invalid archive entry")
        names.add(info.filename.casefold())
    return {i.filename for i in members if not i.is_dir()}


def check_jar(data, resources):
    """Check a fresh Boot artifact against the pinned Git resources, not workspace files."""
    prefix = "BOOT-INF/classes/"
    with ZipFile(io.BytesIO(data)) as jar:
        files = archive_files(jar)
        require(jar.testzip() is None, "JAR checksum")
        manifest = jar.read("META-INF/MANIFEST.MF").decode("utf-8").splitlines()
        for attr, value in (("Main-Class", "org.springframework.boot.loader.launch.JarLauncher"),
                            ("Start-Class", "com.newpet.NewPetApplication"),
                            ("Build-Jdk-Spec", "21"), ("Spring-Boot-Version", "3.5.16")):
            require([v for v in manifest if v.lower().startswith(attr.lower() + ":")]
                    == [attr + ": " + value], "Boot manifest")
        launcher = "org/springframework/boot/loader/launch/JarLauncher.class"
        require(launcher in files and jar.read(launcher).startswith(b"\xca\xfe\xba\xbe"),
                "missing Boot launcher")
        for cls in ("NewPetApplication", "auth/Secrets", "auth/SyntheticAuthGuard", "auth/WeChat"):
            require(jar.read(prefix + "com/newpet/" + cls + ".class")[:8]
                    == b"\xca\xfe\xba\xbe\x00\x00\x00\x41", "Java 21 application classes")
        for lib, entry in DRIVERS.items():
            matches = [f for f in files if re.fullmatch(r"BOOT-INF/lib/" + lib + r"-[0-9][^/]+\.jar", f)]
            require(len(matches) == 1, "missing or ambiguous runtime dependency")
            with ZipFile(io.BytesIO(jar.read(matches[0]))) as dependency:
                require(entry in archive_files(dependency)
                        and dependency.read(entry).startswith(b"\xca\xfe\xba\xbe"),
                        "missing runtime class")
        expected = {"META-INF/MANIFEST.MF", "META-INF/services/java.nio.file.spi.FileSystemProvider",
                    "META-INF/maven/com.newpet/newpet-backend/pom.xml",
                    "META-INF/maven/com.newpet/newpet-backend/pom.properties",
                    "BOOT-INF/layers.idx", "BOOT-INF/classpath.idx"} | {prefix + p for p in RESOURCES}
        for name in files - expected:
            if re.fullmatch(r"BOOT-INF/lib/[^/]+\.jar", name):
                require(jar.getinfo(name).compress_type == ZIP_STORED, "compressed nested JAR")
            else:
                require(name.startswith(("org/springframework/boot/loader/", prefix + "com/newpet/"))
                        and name.endswith(".class"), "unexpected JAR resource")
        for path in RESOURCES:
            require(jar.read(prefix + path) == resources[path], "JAR resource drift")


def plan(revision, jar, resources):
    check_jar(jar, resources)
    return canonical({
        "format": "newpet.server-test.v1", "source_revision": revision,
        "server_jar_sha256": digest(jar), "java": 21,
        "resource_sha256": {p: digest(resources[p]) for p in RESOURCES},
        "required_environment_names": REQUIRED, "required_settings": FIXED,
        "probes_not_run": ["/actuator/health/liveness", "/actuator/health/readiness"],
        "readiness_does_not_verify": ["auth_key", "session_epoch", "wechat", "business_access"],
        "pending": ["isolated_target_and_tls", "separate_migration_job", "api_worker_isolation",
                    "trusted_config_and_test_appids", "runtime_validation"],
        "not_enabled_by_this_tool": ["wallet_posting", "refund", "supplement", "coupon_posting",
                                     "invite", "private_media", "ai", "external_delivery"],
        "release_ready": False, "deployment_authorized": False, "service_started": False,
    })


def tool_environment():
    """Do not pass application settings or credentials through to Git, Maven or tests."""
    keys = ("SystemRoot", "SystemDrive", "WINDIR", "COMSPEC", "PATHEXT", "PATH", "OS",
            "JAVA_HOME", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "TEMP", "TMP", "TMPDIR")
    return {k: os.environ[k] for k in keys if k in os.environ}


def build(jar_root, stamp):
    """Use the pinned Maven version from PATH and a preheated local artifact cache."""
    env = tool_environment()
    env.update(MAVEN_SKIP_RC="true", TZ="UTC", MAVEN_OPTS="-Duser.timezone=UTC -Dfile.encoding=UTF-8")
    mvn = shutil.which("mvn.cmd" if os.name == "nt" else "mvn")
    require(mvn and env.get("JAVA_HOME"), "Maven 3.9.16 and JAVA_HOME for JDK 21 required")
    settings = jar_root.parent / "offline.xml"
    settings.write_text("<settings><offline>true</offline></settings>", encoding="ascii")

    def invoke(*args):
        process = subprocess.run([mvn, *args], cwd=jar_root, env=env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        require(process.returncode == 0, "offline Maven build failed; check JDK and cache")
        return process.stdout

    version = invoke("-B", "-Dstyle.color=never", "-v")
    require(b"Apache Maven 3.9.16 " in version and b"Java version: 21." in version,
            "toolchain mismatch")
    invoke("-o", "-B", "-ntp", "-s", str(settings), "-gs", str(settings),
           "-Dproject.build.outputTimestamp=" + stamp, "clean", "verify")
    reports = jar_root / "target/surefire-reports"
    count = 0
    for report in reports.glob("TEST-*.xml"):
        suite = ET.parse(report).getroot()
        require(all(suite.get(k) == "0" for k in ("failures", "errors", "skipped")),
                "unit suite not green")
        count += int(suite.attrib["tests"])
    require(count > 0 and (reports / "TEST-com.newpet.auth.SyntheticAuthGuardTest.xml").is_file(),
            "missing unit evidence")
    jars = list((jar_root / "target").glob("newpet-backend-*.jar"))
    require(len(jars) == 1, "expected one backend JAR")
    return read_bounded(jars[0]), count


def pack(jar, receipt):
    out = io.BytesIO()
    with ZipFile(out, "w") as z:
        for name, data in (("server.jar", jar), ("server-test-plan.json", receipt)):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            z.writestr(info, data, compress_type=ZIP_STORED)
    require(out.tell() <= MAX_BYTES, "bundle size")
    return out.getvalue()


def verify(data, expected_digest, revision, resources):
    require(digest(data) == expected_digest, "bundle digest mismatch")
    with ZipFile(io.BytesIO(data)) as z:
        require(archive_files(z) == {"server.jar", "server-test-plan.json"}
                and all(i.compress_type == ZIP_STORED for i in z.infolist()), "bundle contents")
        jar = z.read("server.jar")
        require(pack(jar, plan(revision, jar, resources)) == data, "bundle or plan drift")
    return jar


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", "-c", "core.autocrlf=false", *args],
                                   cwd=ROOT, env=tool_environment(), stderr=subprocess.PIPE, timeout=60)


def resource_source(name):
    return ("infra/"+name if name=="wechat/development-appids.json" else "backend/src/main/resources/"+name)


def checked_resources(revision, *tools):
    """Pin the Git revision and executable source text as well as fixed archive resources."""
    require(re.fullmatch("[0-9a-f]{40}", revision) and git("rev-parse", "HEAD").decode().strip() == revision,
            "revision mismatch")
    for tool in (Path(__file__), *tools):
        source = git("show", revision + ":" + tool.resolve().relative_to(ROOT).as_posix())
        require(tool.read_bytes().replace(b"\r\n", b"\n") == source, "working tool mismatch")
    return {p: git("show", revision + ":" + resource_source(p)) for p in RESOURCES}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--revision", required=True, help="Full SHA of the checked-out reviewed commit")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pack", allow_abbrev=False).add_argument("--output", type=Path, required=True)
    check = commands.add_parser("verify", allow_abbrev=False)
    check.add_argument("--bundle", type=Path, required=True)
    check.add_argument("--sha256", required=True, help="Independently retained expected bundle digest")
    check.add_argument("--check-env", action="store_true", help="Check explicit integration input shape only")
    args = parser.parse_args()
    revision = args.revision
    resources = checked_resources(revision)
    result = {"source_revision": revision, "command": args.command, "release_ready": False,
              "environment_shape": "not_checked", "service_started": False}
    if args.command == "pack":
        out = args.output.resolve()
        require(out.suffix.lower() == ".zip" and not out.is_relative_to(ROOT)
                and not args.output.is_symlink() and not out.exists(), "choose a new external zip")
        with TemporaryDirectory(prefix="newpet-build-") as tmp:
            with ZipFile(io.BytesIO(git("archive", "--format=zip", revision, "backend", "infra/wechat/development-appids.json"))) as sources:
                names = archive_files(sources)
                require(all(k=="infra/wechat/development-appids.json" or k.startswith("backend/") and not k.startswith("backend/target/")
                            for k in names), "unexpected source layout")
                sources.extractall(tmp)
            stamp = git("show", "-s", "--format=%ct", revision).decode().strip()
            require(stamp.isdecimal(), "commit timestamp")
            jar, result["unit_tests"] = build(Path(tmp) / "backend", stamp)
        data = pack(jar, plan(revision, jar, resources))
        verify(data, digest(data), revision, resources)
        with TemporaryDirectory(prefix=".newpet-", dir=out.parent) as tmp:
            pending = Path(tmp) / "candidate.zip"
            pending.write_bytes(data)
            os.link(pending, out)  # Publish complete bytes without replacing a prior candidate.
    else:
        data = read_bounded(args.bundle)
        jar = verify(data, args.sha256, revision, resources)
        if args.check_env:
            check_environment(os.environ)
            result["environment_shape"] = "matched"
    result.update(bundle_sha256=digest(data), server_jar_sha256=digest(jar))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (Rejected, OSError, BadZipFile, KeyError, ValueError, RuntimeError, EOFError,
            ET.ParseError, subprocess.SubprocessError, zlib.error) as error:
        print("Server test candidate rejected:", error if isinstance(error, Rejected) else "invalid input or build",
              file=sys.stderr)
        sys.exit(1)
