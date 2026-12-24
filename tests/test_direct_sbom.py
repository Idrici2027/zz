"""Tests for the declared direct-dependency SPDX inventory."""

import configparser
import json
import tempfile
import unittest
from pathlib import Path

from tools.generate_direct_sbom import COMPONENTS, build_sbom, validate_pins

ROOT = Path(__file__).resolve().parents[1]


class DirectSbomTests(unittest.TestCase):
    def test_developer_tools_are_excluded_from_android_source(self):
        spec = configparser.ConfigParser(interpolation=None)
        spec.read(ROOT / "buildozer.spec", encoding="utf-8")
        excluded = {item.strip() for item in spec["app"].get("source.exclude_dirs", "").split(",")}
        self.assertIn("tools", excluded)
        self.assertIn("tests", excluded)

    def test_sbom_is_spdx_23_with_unique_direct_components(self):
        sbom = build_sbom(ROOT, "2026-12-21T00:00:00Z")
        package_ids = [package["SPDXID"] for package in sbom["packages"]]
        self.assertEqual(sbom["spdxVersion"], "SPDX-2.3")
        self.assertEqual(len(sbom["packages"]), 9)
        self.assertEqual(len(package_ids), len(set(package_ids)))
        self.assertEqual(len(sbom["relationships"]), len(sbom["packages"]))
        self.assertIn("no APK built", sbom["name"])

    def test_all_package_records_have_license_evidence_and_scope_caveat(self):
        sbom = build_sbom(ROOT, "2026-12-21T00:00:00Z")
        self.assertEqual(
            {package["name"] for package in sbom["packages"]}, {item["name"] for item in COMPONENTS}
        )
        for package in sbom["packages"]:
            self.assertTrue(package["sourceInfo"].startswith("Scope:"))
            self.assertIn("Official license evidence: https://", package["sourceInfo"])
            self.assertIn("does not enumerate transitive", package["sourceInfo"])
            self.assertEqual(package["licenseConcluded"], "NOASSERTION")

    def test_unresolved_platform_licenses_remain_noassertion(self):
        sbom = build_sbom(ROOT, "2026-12-21T00:00:00Z")
        licenses = {package["name"]: package["licenseDeclared"] for package in sbom["packages"]}
        self.assertEqual(licenses["Android SDK Platform"], "NOASSERTION")
        self.assertEqual(licenses["Android NDK"], "NOASSERTION")

    def test_generator_refuses_manifest_pin_drift(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "requirements-build.txt").write_text(
                "buildozer==1.5.0\nCython==3.3.2\nsetuptools==84.2.1\n", encoding="utf-8"
            )
            (root / "requirements-dev.txt").write_text("ruff==0.11.4\n", encoding="utf-8")
            (root / "buildozer.spec").write_text(
                "[app]\nrequirements=python3==3.12.3,hostpython3==3.12.3,kivy==2.3.1\n"
                "p4a.commit=58d21141f17c889bf8585f5665921d72028f8831\n"
                "android.api=31\nandroid.minapi=27\nandroid.ndk=28c\n",
                encoding="utf-8",
            )
            validate_pins(root)
            (root / "requirements-dev.txt").write_text("ruff==0.11.5\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Ruff"):
                build_sbom(root, "2026-12-21T00:00:00Z")

    def test_stored_sbom_is_valid_json_and_matches_generated_inventory(self):
        stored_path = ROOT / "docs/direct-dependencies.spdx.json"
        self.assertTrue(stored_path.is_file())
        stored = json.loads(stored_path.read_text(encoding="utf-8"))
        generated = build_sbom(ROOT, stored["creationInfo"]["created"])
        self.assertEqual(stored, generated)


if __name__ == "__main__":
    unittest.main()
