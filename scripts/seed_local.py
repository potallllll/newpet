"""Load the K1 synthetic fixtures into the migrated, loopback-only development database."""

import argparse
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysql-client", help="use a native mysql client instead of Docker Compose")
    args = parser.parse_args()
    if os.environ.get("NEWPET_AUTH_ENVIRONMENT") != "local":
        parser.error("local seed requires NEWPET_AUTH_ENVIRONMENT=local")

    client_args = ["--batch", "--skip-column-names", "--default-character-set=utf8mb4",
                   "--user=newpet_dev", "--database=newpet_dev"]
    env = os.environ.copy()
    if args.mysql_client:
        port = os.environ.get("NEWPET_MYSQL_PORT", "13306")
        if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
            parser.error("NEWPET_MYSQL_PORT must be a valid local port")
        if not env.get("NEWPET_DB_PASSWORD"):
            parser.error("NEWPET_DB_PASSWORD is required for the local mysql client")
        env["MYSQL_PWD"] = env["NEWPET_DB_PASSWORD"]
        command = [args.mysql_client, "--no-defaults", "--protocol=TCP", "--host=127.0.0.1",
                   f"--port={port}", "--connect-timeout=5", *client_args]
    else:
        command = [
            "docker", "compose", "--env-file", "infra/.env.dev", "-f", "infra/docker-compose.dev.yml",
            "exec", "-T", "mysql", "sh", "-c", 'export MYSQL_PWD="$MYSQL_PASSWORD"; exec mysql "$@"',
            "mysql", "--protocol=TCP", "--host=127.0.0.1", *client_args,
        ]
    payload = (ROOT / "infra/seed/local-test.sql").read_bytes()
    completed = subprocess.run(command, cwd=ROOT, env=env, input=payload, timeout=60, check=False)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
