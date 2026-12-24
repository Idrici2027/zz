"""Canonical single-agent end-to-end acceptance scenario."""

import tempfile
import unittest
from pathlib import Path

from agentz import AgentController, AgentState
from agentz.checkpoint_store import CheckpointStore, ExecutionCheckpointStore
from agentz.decision import DecisionEngine
from agentz.execution import ExecutionEngine
from agentz.executor import default_registry_and_executor
from agentz.memory import MemoryKind, PersistentMemory
from agentz.orchestration import RequestExecutor, ToolBinding
from agentz.verification import VerificationStatus


class SingleAgentE2ETests(unittest.TestCase):
    def test_canonical_arabic_request_completes_with_verified_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root / "workspace")
            memory = PersistentMemory(root / "memory.json")
            state_store = CheckpointStore(root / "state.json")
            execution_store = ExecutionCheckpointStore(root / "execution.json")
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                    checkpoint_store=execution_store,
                ),
                checkpoint_store=state_store,
                memory=memory,
            )

            report = controller.run(
                "اكتب ملف النتيجة ثم راجعه",
                task_id="canonical-e2e-1",
                bindings={
                    "step-001": ToolBinding(
                        "write_artifact", {"path": "result.txt", "content": "تم"}
                    ),
                    "step-002": ToolBinding("list_workspace", {}),
                    "step-003": ToolBinding("list_workspace", {}),
                },
            )

            self.assertEqual(report.task.state, AgentState.SUCCEEDED)
            self.assertEqual(report.request.status, "succeeded")
            self.assertEqual(
                report.request.verification.status,
                VerificationStatus.VERIFIED,
            )
            self.assertIsNone(report.request.recovery)
            self.assertEqual(
                (root / "workspace" / "result.txt").read_text(encoding="utf-8"),
                "تم",
            )
            self.assertEqual(
                state_store.load().get_task("canonical-e2e-1").state,
                AgentState.SUCCEEDED,
            )
            self.assertEqual(
                execution_store.load().status,
                "succeeded",
            )
            self.assertEqual(len(memory.list(kind=MemoryKind.EPISODIC)), 2)
            payload = report.to_dict()
            self.assertIn("decision", payload["request"])
            self.assertIn("execution", payload["request"])
            self.assertIn("verification", payload["request"])
            self.assertIn("recovery", payload["request"])


if __name__ == "__main__":
    unittest.main()
