"""Tests for the secret-free build provenance reporter."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.build_snapshot import _tool_version, collect_snapshot

ROOT = Path(__file__).resolve().parents[1]


class BuildSnapshotTests(unittest.TestCase):
    def test_records_android_target_and_spec_hash(self):
        snapshot = collect_snapshot(ROOT)
        self.assertEqual(snapshot["android"]["android_api"], "31")
        self.assertEqual(snapshot["android"]["android_minapi"], "27")
        self.assertEqual(len(snapshot["input_sha256"]["buildozer.spec"]), 64)
        self.assertIsNotNone(snapshot["git_commit"])

    def test_snapshot_is_valid_json_data(self):
        snapshot = collect_snapshot(ROOT)
        decoded = json.loads(json.dumps(snapshot))
        self.assertEqual(decoded["schema_version"], 1)

    def test_uses_configured_p4a_source_dir_for_revision(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            p4a_dir = root / ".buildozer/android/platform/p4a-source"
            p4a_dir.mkdir(parents=True)
            (root / "buildozer.spec").write_text(
                "[app]\np4a.commit=expected\n"
                "p4a.source_dir=.buildozer/android/platform/p4a-source\n",
                encoding="utf-8",
            )

            def fake_git(path, *args):
                return "actual-p4a-commit" if Path(path) == p4a_dir else None

            with patch("tools.build_snapshot._git", side_effect=fake_git):
                snapshot = collect_snapshot(root)

        self.assertEqual(snapshot["p4a_checkout_commit"], "actual-p4a-commit")

    def test_does_not_collect_environment_secrets(self):
        sentinel = "do-not-leak-this-token"
        with patch.dict(os.environ, {"OPENAI_API_KEY": sentinel, "TEST_PASSWORD": sentinel}):
            rendered = json.dumps(collect_snapshot(ROOT))
        self.assertNotIn(sentinel, rendered)
        self.assertNotIn("OPENAI_API_KEY", rendered)
        self.assertNotIn("TEST_PASSWORD", rendered)

    def test_missing_tool_is_reported_as_unavailable(self):
        with patch("tools.build_snapshot.shutil.which", return_value=None):
            self.assertIsNone(_tool_version(("missing-tool", "--version")))


if __name__ == "__main__":
    unittest.main()
