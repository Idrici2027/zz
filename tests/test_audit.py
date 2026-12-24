import json
import tempfile
import unittest
from pathlib import Path

from agentz.audit import AuditEvent, AuditLog, AuditLogError
from agentz.decision import DecisionEngine
from agentz.execution import ExecutionEngine, StepStatus
from agentz.executor import default_registry_and_executor
from agentz.orchestration import RequestExecutor, ToolBinding


class AuditLogTests(unittest.TestCase):
    def test_redacts_nested_secret_fields_and_sets_private_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.jsonl"
            log = AuditLog(path)
            log.append(
                AuditEvent(
                    "request-1",
                    "tool_started",
                    {
                        "arguments": {
                            "path": "result.txt",
                            "api_key": "do-not-store",
                            "nested": {"password": "also-secret"},
                        }
                    },
                )
            )

            event = log.read()[0]
            self.assertEqual(event["details"]["arguments"]["path"], "result.txt")
            self.assertEqual(event["details"]["arguments"]["api_key"], "[REDACTED]")
            self.assertEqual(event["details"]["arguments"]["nested"]["password"], "[REDACTED]")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("do-not-store", path.read_text(encoding="utf-8"))

    def test_rejects_empty_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            log = AuditLog(Path(directory) / "audit.jsonl")
            with self.assertRaises(AuditLogError):
                log.append(AuditEvent("", "event", {}))

    def test_request_executor_records_start_and_finish(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, tool_executor = default_registry_and_executor(directory)
            audit = AuditLog(Path(directory) / "audit.jsonl")
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=tool_executor,
                audit_log=audit,
            )
            report = service.run(
                "اكتب ملف النتيجة",
                request_id="audit-request",
                bindings={
                    "step-001": ToolBinding(
                        "write_artifact",
                        {"path": "result.txt", "content": "private body"},
                    ),
                    "step-002": ToolBinding("list_workspace", {}),
                },
            )

            self.assertEqual(report.status, StepStatus.SUCCEEDED.value)
            events = audit.read()
            self.assertEqual(
                [event["event"] for event in events],
                ["tool_started", "tool_finished", "tool_started", "tool_finished"],
            )
            self.assertTrue(all(event["request_id"] == "audit-request" for event in events))
            raw = json.dumps(events, ensure_ascii=False)
            self.assertNotIn("private body", raw)


if __name__ == "__main__":
    unittest.main()
