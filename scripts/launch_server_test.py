"""Check, or explicitly launch, a digest-pinned NewPet integration server bundle."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
import zlib

# Also work under "python -I -B" (ignore PYTHONPATH and the user site).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_server_test as server  # noqa: E402

ROLE_CLASSES = (
    "IntegrationRole", "IntegrationRole$Worker", "NewPetApplication$StandaloneScheduling",
)
SHA256 = re.compile(r"[0-9a-f]{64}", re.ASCII)
JAVA_VERSION = re.compile(r'JAVA_VERSION="21(?:\.[0-9]+)*(?:\+[0-9]+)?"', re.ASCII)


class LaunchParser(argparse.ArgumentParser):
    def error(self, ignored):
        # Do not echo unknown options or malformed values.
        raise server.Rejected("invalid launch arguments")


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error("duplicate option")
        setattr(namespace, self.dest, values)


def local_path(path, *, directory=False):
    """Read local, regular paths; never write into the source checkout or traverse links."""
    p = path.absolute()
    server.require(not p.drive.startswith("\\\\") and all(":" not in piece for piece in p.parts[1:])
                   and p == p.resolve(strict=True) and not p.is_relative_to(server.ROOT),
                   "expected an external local path")
    for part in (p, *p.parents):
        info = part.lstat()
        reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        is_expected = stat.S_ISREG if part == p and not directory else stat.S_ISDIR
        server.require(not reparse and is_expected(info.st_mode), "expected a regular local path")
    return p


def java_executable(env):
    home = Path(env.get("JAVA_HOME", ""))
    server.require(home.is_absolute(), "explicit Java 21 installation required")
    home = local_path(home, directory=True)
    with local_path(home / "release").open("rb") as f:
        data = f.read(65537)
    server.require(len(data) <= 65536, "invalid Java release metadata")
    version = [line for line in data.decode("utf-8").splitlines() if line.startswith("JAVA_VERSION=")]
    server.require(len(version) == 1 and JAVA_VERSION.fullmatch(version[0]), "expected Java 21")
    java = local_path(home / "bin" / ("java.exe" if os.name == "nt" else "java"))
    server.require(os.access(java, os.X_OK), "expected an executable Java 21 installation")
    return java


def scratch_directory(env):
    # No user-controlled output option. Use this account's standard local temp area.
    if os.name == "nt":
        profile_temp = Path(env.get("LOCALAPPDATA", ""))
        server.require(profile_temp.is_absolute(), "expected private account temporary storage")
        return local_path(profile_temp / "Temp", directory=True)
    scratch = local_path(Path("/tmp"), directory=True)
    mode = scratch.stat().st_mode
    server.require(not mode & (stat.S_IWGRP | stat.S_IWOTH) or mode & stat.S_ISVTX,
                   "unsafe temporary storage permissions")
    return scratch


def check_role_classes(jar):
    with ZipFile(BytesIO(jar)) as z:
        for cls in ROLE_CLASSES:
            path = "BOOT-INF/classes/com/newpet/" + cls + ".class"
            server.require(path in z.namelist() and z.read(path)[:8] == b"\xca\xfe\xba\xbe\x00\x00\x00\x41",
                           "missing integration role code")


def run_java(java, scratch, jar, expected_sha, config):
    with TemporaryDirectory(prefix="newpet-test-launch-", dir=scratch) as tmp:
        work = Path(tmp)
        jar_file = work / "server.jar"
        with jar_file.open("xb") as f:
            f.write(jar)
        server.require(server.digest(server.read_bounded(jar_file)) == expected_sha, "temporary JAR mismatch")
        # Do not load adjacent application files or pass options, inherited Java settings, or
        # secrets on the command line. Do not relay raw child diagnostics into review logs.
        return subprocess.run(
            [str(java), "-Djava.io.tmpdir=" + tmp, "-jar", str(jar_file),
             "--spring.config.location=classpath:/application.yml"],
            cwd=work, env=config, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, check=False,
        ).returncode


def checked_launch(args, env):
    # An absent or wrong scope fails before reading artifacts or invoking Java.
    config = server.check_environment(env, args.role)
    if os.name == "nt":
        system_root = env.get("SYSTEMROOT") or env.get("SystemRoot")
        server.require(system_root and Path(system_root).is_absolute(), "Windows system root required")
        config["SystemRoot"] = system_root
    server.require(SHA256.fullmatch(args.sha256) and SHA256.fullmatch(args.jar_sha256),
                   "expected independent SHA-256 values")
    resources = server.checked_resources(args.revision, Path(__file__))
    server.require(args.bundle.suffix.lower() == ".zip", "expected a server bundle ZIP")
    artifact = local_path(args.bundle)
    jar = server.verify(server.read_bounded(artifact), args.sha256, args.revision, resources)
    server.require(server.digest(jar) == args.jar_sha256, "JAR digest mismatch")
    check_role_classes(jar)
    java = java_executable(env)
    scratch = scratch_directory(env)

    result = {"source_revision": args.revision, "role": args.role,
              "bundle_sha256": args.sha256, "server_jar_sha256": args.jar_sha256,
              "process_started": False, "readiness_verified": False, "release_ready": False}
    if args.launch:
        code = run_java(java, scratch, jar, args.jar_sha256, config)
        result.update(status="process_exited", process_started=True, process_exit_code=code)
        return result, 0 if code == 0 else 1
    return {**result, "status": "checked_only"}, 0


def main(argv=None):
    parser = LaunchParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--role", choices=("integration-api", "integration-worker"),
                        action=Once, required=True)
    parser.add_argument("--revision", action=Once, required=True)
    parser.add_argument("--bundle", action=Once, required=True, type=Path)
    parser.add_argument("--sha256", action=Once, required=True, help="Trusted bundle SHA-256 retained separately")
    parser.add_argument("--jar-sha256", action=Once, required=True, help="Trusted JAR SHA-256 retained separately")
    parser.add_argument("--launch", action="store_true", help="Start only after external test approval")
    try:
        record, code = checked_launch(parser.parse_args(argv), dict(os.environ))
    except server.Rejected as error:
        print("Integration launch rejected:", error, file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError, BadZipFile, ValueError, KeyError, RuntimeError,
            EOFError, zlib.error):
        print("Integration launch rejected: invalid local input or process failure", file=sys.stderr)
        return 1
    print(json.dumps(record, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
