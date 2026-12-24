import tempfile
import unittest
from pathlib import Path

from agentz.executor import default_registry_and_executor
from agentz.tools import ToolCall


class BuiltinExecutorTests(unittest.TestCase):
    def test_reads_utf8_artifact_inside_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "notes.txt").write_text("محتوى محلي", encoding="utf-8")
            registry, executor = default_registry_and_executor(root)

            observation = executor.execute(
                registry.validate_call("read_artifact", {"path": "notes.txt"})
            )

            self.assertTrue(observation.ok)
            self.assertEqual(observation.data["content"], "محتوى محلي")
            self.assertEqual(observation.evidence, ("notes.txt",))

    def test_rejects_missing_or_escaping_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root)

            missing = executor.execute(
                registry.validate_call("read_artifact", {"path": "missing.txt"})
            )
            escaping = executor.execute(
                registry.validate_call("read_artifact", {"path": "../outside.txt"})
            )

            self.assertFalse(missing.ok)
            self.assertFalse(escaping.ok)

    def test_direct_forged_read_url_call_is_blocked_by_executor_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            _registry, executor = default_registry_and_executor(directory)
            forged_call = ToolCall("read_url", "1.0", {"url": "https://example.org"}, False)

            observation = executor.execute(forged_call)

        self.assertFalse(observation.ok)
        self.assertIn("network access is disabled", observation.summary)


if __name__ == "__main__":
    unittest.main()
