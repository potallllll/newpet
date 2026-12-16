"""Independent synthetic controls for the M5.3 blank register and compiled entry graph."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from verify_m53_offline_entries import (FixtureError, IDS, REGISTER, TITLE, check_register,
                                        check_role)


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class Register(unittest.TestCase):
    def test_repository_template_is_unfilled(self):
        self.assertEqual(check_register(REGISTER), 27)

    def changed(self, mutate):
        with REGISTER.open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            fields, rows = reader.fieldnames, list(reader)
        mutate(rows)
        with TemporaryDirectory() as tmp:
            p = Path(tmp, "register.csv")
            with p.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
            with self.assertRaises(FixtureError):
                check_register(p)

    def test_missing_staff_registration(self):
        self.changed(lambda rows: rows.remove(next(r for r in rows if (r["slot"], r["audience"]) ==
                                                  ("registration", "staff"))))

    def test_receipt_must_match_audience(self):
        self.changed(lambda rows: next(r for r in rows if r["slot"] == "build").update(
            receipt_key="build/shared/immutable-artifact-ref"))

    def test_build_authority_cannot_be_qa(self):
        self.changed(lambda rows: next(r for r in rows if r["slot"] == "build").update(authority="qa_owner"))

    def test_build_reference_cannot_be_review(self):
        self.changed(lambda rows: next(r for r in rows if r["slot"] == "build").update(
            receipt_key="review/customer/immutable-artifact-ref"))

    def test_real_evidence_does_not_belong_in_template(self):
        self.changed(lambda rows: next(r for r in rows if r["slot"] == "qa-device").update(state="passed"))


class Graph(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name) / "customer-miniapp"
        self.root = self.app / "dist/build/mp-weixin"
        self.home = self.root / "pages/index/index.json"
        self.project = self.root / "project.config.json"
        self.srcpage = self.app / "src/pages.json"
        title = TITLE["customer"]
        save_json(self.app / "src/manifest.json", {"name": title, "mp-weixin": {
            "appid": IDS["placeholder"]["customer"], "setting": {"urlCheck": True, "ignoreDevUnusedFiles": False}}})
        self.page = {"path": "pages/index/index", "style": {"navigationBarTitleText": title}}
        save_json(self.srcpage, {"pages": [self.page]})
        save_json(self.project, {"appid": IDS["synthetic"]["customer"], "compileType": "miniprogram",
                                 "projectname": title, "setting": {"urlCheck": True, "ignoreDevUnusedFiles": False}})
        save_json(self.root / "app.json", {"pages": ["pages/index/index"]})
        (self.root / "app.js").write_text("/* fixture */", encoding="utf-8")
        save_json(self.home, {"navigationBarTitleText": title, "usingComponents": {
            "customer-history": "./CustomerHistory", "customer-wallet": "./CustomerWallet"}})
        for name, inputs in (("CustomerWallet", {"nested": "../../components/Nested"}),
                             ("CustomerHistory", {"common": "/components/Nested"}),
                             ("../../components/Nested", {})):
            save_json(self.home.parent / (name + ".json"), {"component": True, "usingComponents": inputs})
        for p in ("pages/index/index", "pages/index/CustomerWallet", "pages/index/CustomerHistory",
                  "components/Nested"):
            for ext in (".js", ".wxml"):
                (self.root / (p + ext)).write_text("/* fixture */", encoding="utf-8")

    def reject(self):
        with self.assertRaises((FixtureError, OSError)):
            check_role("customer", self.app, "synthetic")

    def modify(self, path, **changes):
        record = json.loads(path.read_text(encoding="utf-8"))
        save_json(path, {**record, **changes})

    def test_nested_shared_component_keeps_unique_count(self):
        self.assertEqual(check_role("customer", self.app, "synthetic"), {"pages": 1, "components": 3, "refs": 4})

    def test_wrong_expected_fixture(self):
        with self.assertRaises(FixtureError):
            check_role("customer", self.app, "placeholder")

    def test_swapped_id(self):
        self.modify(self.project, appid=IDS["synthetic"]["staff"])
        self.reject()

    def test_label_not_enough_if_role_components_are_swapped(self):
        self.modify(self.home, usingComponents={"staff-performance": "./StaffPerformance"})
        self.reject()

    def test_string_urlcheck_is_not_a_boolean(self):
        self.modify(self.project, setting={"urlCheck": "true"})
        self.reject()

    def test_pruning_cannot_be_enabled_omitted_or_stringified(self):
        for patch in ({}, {"ignoreDevUnusedFiles": True}, {"ignoreDevUnusedFiles": "false"}):
            with self.subTest(patch=patch):
                self.modify(self.project, setting={"urlCheck": True, **patch})
                self.reject()

    def test_compiled_route_omitted(self):
        save_json(self.srcpage, {"pages": [self.page, {"path": "pages/extra/index"}]})
        self.reject()

    def test_unhandled_subpackage_is_not_silently_skipped(self):
        self.modify(self.root / "app.json", subPackages=[{"root": "extra", "pages": ["other"]}])
        self.reject()

    def test_missing_nested_markup(self):
        (self.root / "components/Nested.wxml").unlink()
        self.reject()

    def test_empty_entry_js(self):
        (self.root / "pages/index/index.js").write_bytes(b"")
        self.reject()

    def test_page_cannot_satisfy_component(self):
        self.modify(self.root / "components/Nested.json", component=False)
        self.reject()

    def test_private_override_not_accepted(self):
        save_json(self.root / "project.private.config.json", {})
        self.reject()


if __name__ == "__main__":
    unittest.main(verbosity=2)
