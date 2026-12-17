"""Exercise the release gate on separate synthetic build outputs and policies."""

import json
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "scripts/check_miniapp_release.py"
CUSTOMER = "wx0000000000000001"
STAFF = "wx0000000000000002"
TEST = "wx0000000000000003"


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def main():
    with TemporaryDirectory(prefix="newpet-stage11-release-") as temp:
        fixture = Path(temp)
        customer = fixture / "customer"
        staff = fixture / "staff"
        for app in (customer, staff):
            app.mkdir()
            (app / "pages").mkdir()
            (app / "pages/index.js").write_text("Page({});\n", encoding="utf-8")
            (app / "pages/index.wxml").write_text("<view/>", encoding="utf-8")
            write_json(app / "app.json", {"pages": ["pages/index"]})
            (app / "app.js").write_text("App({});\n", encoding="utf-8")
        # Transient stand-ins, never registered IDs. The five public fixtures
        # below must be rejected even when accidentally placed on an allowlist.
        customer_ok, staff_ok = ("wx" + secrets.token_hex(8) for _ in range(2))
        policy_path = fixture / "production-policy.json"
        backend_path = fixture / "effective-backend.json"
        policy = {"environment": "production", "official_appids": {"customer": customer_ok, "staff": staff_ok},
                  "known_test_appids": [TEST]}
        backend = {"auth_environment": "production", "mock_auth_enabled": False,
                   "appids": {"customer": customer_ok, "staff": staff_ok}}
        count = 0

        def gate(name, valid, customer_id=customer_ok, staff_id=staff_ok, production_policy=policy,
                 backend_config=backend, mode="release", staff_root=staff, phase="build", receipt=None,
                 settings=None, project_root="./"):
            nonlocal count
            write_json(customer / "project.config.json", {"appid": customer_id, "setting":
                       {"urlCheck": True} if settings is None else settings, "miniprogramRoot": project_root})
            write_json(staff / "project.config.json", {"appid": staff_id, "setting": {"urlCheck": True}})
            write_json(policy_path, production_policy)
            write_json(backend_path, backend_config)
            command = [sys.executable, "-B", str(GUARD), "--mode", mode, "--phase", phase,
                       "--customer-artifact", str(customer), "--staff-artifact", str(staff_root),
                       "--release-policy", str(policy_path), "--backend-effective", str(backend_path)]
            if receipt:
                command.extend(["--approved-receipt", str(receipt)])
            proc = subprocess.run(
                command,
                capture_output=True,
                encoding="utf-8",
                timeout=20,
            )
            if valid:
                assert proc.returncode == 0, proc.stderr
                digests = json.loads(proc.stdout)["artifact_tree_sha256"]
                assert set(digests) == {"customer", "staff"}
                assert all(len(value) == 64 for value in digests.values())
            else:
                assert proc.returncode == 1, (name, proc.stdout, proc.stderr)
                assert not proc.stdout
                assert "Release rejected" in proc.stderr
                assert all(appid not in proc.stderr for appid in (customer_id, staff_id, CUSTOMER, STAFF, TEST, customer_ok, staff_ok))
                digests = None
            count += 1
            print(f"PASS {name}")
            return digests

        first = gate("protected independent production artifacts", True)
        receipt_path = fixture / "approved-receipt.json"
        write_json(receipt_path, {"artifact_tree_sha256": first})
        gate("upload verifies the approved artifact receipt", True, phase="upload", receipt=receipt_path)
        gate("upload fails when the build receipt is absent", False, phase="upload")
        gate("development mode cannot upload", False, mode="development")
        gate("customer placeholder rejected", False, customer_id="YOUR_CUSTOMER_APPID")
        gate("staff placeholder rejected", False, staff_id="YOUR_STAFF_APPID")
        gate("tourist simulator AppID rejected", False, customer_id="touristappid")
        gate("compiled test AppID rejected", False, customer_id=TEST)
        registered = json.loads((ROOT / "infra/wechat/development-appids.json").read_bytes())["known_test_appids"][0]
        wrong_mapping = {"customer": registered, "staff": staff_ok}
        gate("registered integration AppID rejected even when the production policy omits it", False,
             customer_id=registered, production_policy={**policy, "official_appids": wrong_mapping},
             backend_config={**backend, "appids": wrong_mapping})
        gate("known test AppID rejected even if placed in production allowlist", False,
             production_policy={**policy, "official_appids": {"customer": TEST, "staff": staff_ok}})
        gate("same compiled AppID in both artifacts rejected", False, staff_id=customer_ok)
        gate("swapped customer and staff build outputs rejected", False, customer_id=staff_ok, staff_id=customer_ok)
        gate("non-production backend rejected", False, backend_config={**backend, "auth_environment": "integration"})
        gate("backend sender mapping mismatch rejected", False,
             backend_config={**backend, "appids": {"customer": staff_ok, "staff": customer_ok}})
        gate("production mock authentication rejected", False, backend_config={**backend, "mock_auth_enabled": True})
        gate("same build directory cannot serve both roles", False, staff_root=customer)
        from verify_m53_offline_entries import IDS
        for index, synthetic in enumerate([CUSTOMER, STAFF, TEST, *IDS["synthetic"].values()]):
            wrong_mapping = {"customer": synthetic, "staff": staff_ok}
            gate(f"synthetic fixture {index + 1} rejected independently of policy", False,
                 customer_id=synthetic, production_policy={**policy, "official_appids": wrong_mapping,
                                                          "known_test_appids": []},
                 backend_config={**backend, "appids": wrong_mapping})
        for settings in ({}, {"urlCheck": False}, {"urlCheck": "true"}, {"urlCheck": 1}):
            gate(f"domain checks must be explicit booleans: {settings}", False, settings=settings)
        gate("project cannot redirect to an unchecked root", False, project_root="other/")
        for name in ("app.js", "pages/index.js", "pages/index.wxml"):
            path = staff / name
            original = path.read_bytes()
            path.unlink()
            gate(f"missing {name} rejected", False)
            path.write_bytes(b" ")
            gate(f"empty {name} rejected", False)
            path.write_bytes(original)
        for bad in ([], ["../index"], [{}], ["pages/index", "pages/index"]):
            write_json(staff / "app.json", {"pages": bad})
            gate("invalid page registration rejected", False)
        (staff / "app.json").write_text('{"pages":[],"pages":["pages/index"]}', encoding="utf-8")
        gate("ambiguous manifest rejected", False)
        write_json(staff / "app.json", {"pages": ["pages/index"]})
        private_override = staff / "project.private.config.json"
        write_json(private_override, {"appid": TEST})
        gate("private project override rejected", False)
        private_override.unlink()
        (staff / "app.json").unlink()
        gate("missing compiled app manifest rejected", False)
        write_json(staff / "app.json", {"pages": ["pages/index"]})
        (staff / "app.js").write_text("App({changed:true});\n", encoding="utf-8")
        second = gate("same AppID with rebuilt application is accepted for a new digest", True)
        assert first["staff"] != second["staff"] and first["customer"] == second["customer"]
        gate("modified code cannot be uploaded using the old receipt", False, phase="upload", receipt=receipt_path)
        print(f"{count} release gate cases passed.")


if __name__ == "__main__":
    main()
