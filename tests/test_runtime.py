"""Acceptance tests for the bounded local agent runtime."""

import tempfile
import unittest
from pathlib import Path

from agentz.executor import default_registry_and_executor
from agentz.memory import MemoryKind, PersistentMemory
from agentz.runtime import AgentRuntime, ModelDecision, ToolObservation
from agentz.state_engine import AgentState
from agentz.tools import ToolCall, ToolRegistry, ToolRisk, ToolSpec


class ScriptedModel:
    """Return deterministic decisions and retain the prompts it received."""

    is_local = True

    def __init__(self, decisions):
        self.decisions = iter(decisions)
        self.calls = []

    def decide(self, *, goal, history, available_tools):
        self.calls.append({"goal": goal, "history": history, "available_tools": available_tools})
        return next(self.decisions)


class RecordingExecutor:
    def __init__(self):
        self.calls = []
        self.network_flags = []

    def execute(self, call: ToolCall, *, allow_network=False) -> ToolObservation:
        self.calls.append(call)
        self.network_flags.append(allow_network)
        return ToolObservation(True, "completed", {"tool": call.tool_name}, (call.tool_name,))


class RuntimeTests(unittest.TestCase):
    def test_finish_without_successful_tool_observation_is_rejected(self):
        model = ScriptedModel([ModelDecision("finish", evidence=("verified locally",))])
        runtime = AgentRuntime(model=model, registry=ToolRegistry(), executor=RecordingExecutor())

        report = runtime.run("اختبر النتيجة", task_id="runtime-finish")

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["state"]["state"], AgentState.FAILED.value)
        self.assertEqual(report["evidence"], [])
        self.assertIn("unverified_finish_rejected", [event["reason"] for event in report["audit"]])

    def test_model_exception_returns_a_recorded_safe_failure(self):
        class BrokenModel:
            is_local = True

            def decide(self, **_kwargs):
                raise RuntimeError("private adapter detail")

        report = AgentRuntime(
            model=BrokenModel(),
            registry=ToolRegistry(),
            executor=RecordingExecutor(),
        ).run("اختبر النموذج", task_id="runtime-model-error")

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["state"]["state"], AgentState.FAILED.value)
        self.assertEqual(report["history"][0]["error_type"], "RuntimeError")
        self.assertNotIn("private adapter detail", str(report))

    def test_tool_exception_is_observed_as_failure_and_cannot_succeed(self):
        class BrokenExecutor:
            def execute(self, _call):
                raise RuntimeError("private adapter detail")

        model = ScriptedModel(
            [
                ModelDecision("tool_call", tool_name="record", arguments={"value": "ok"}),
                ModelDecision("finish", evidence=("record",)),
            ]
        )
        report = AgentRuntime(
            model=model,
            registry=self._record_registry(),
            executor=BrokenExecutor(),
        ).run("نفذ وسجل", task_id="runtime-tool-error")

        self.assertEqual(report["status"], "failed")
        self.assertFalse(report["history"][1]["observation"]["ok"])
        self.assertEqual(
            report["history"][1]["observation"]["data"], {"error_type": "RuntimeError"}
        )
        self.assertNotIn("private adapter detail", str(report))

    def _record_registry(self):
        registry = ToolRegistry()
        registry.register(
            ToolSpec.create(
                "record",
                "1.0",
                "Record a local observation",
                required_arguments=("value",),
                allowed_arguments=("value",),
            )
        )
        return registry

    def test_tool_observation_is_returned_to_model_before_finish(self):
        model = ScriptedModel(
            [
                ModelDecision("tool_call", tool_name="record", arguments={"value": "ok"}),
                ModelDecision("finish", evidence=("record",)),
            ]
        )
        executor = RecordingExecutor()
        runtime = AgentRuntime(model=model, registry=self._record_registry(), executor=executor)

        report = runtime.run("نفذ وسجل", task_id="runtime-observe")

        self.assertEqual(report["status"], "succeeded")
        self.assertEqual(len(executor.calls), 1)
        self.assertTrue(model.calls[1]["history"][1]["observation"]["ok"])
        self.assertEqual(report["state"]["state"], AgentState.SUCCEEDED.value)

    def test_network_tool_is_hidden_and_never_dispatched_by_default(self):
        registry = ToolRegistry()
        registry.register(
            ToolSpec.create(
                "read_url",
                "1.0",
                "Read a public page",
                required_arguments=("url",),
                allowed_arguments=("url",),
                network_access=True,
            )
        )
        model = ScriptedModel(
            [ModelDecision("tool_call", tool_name="read_url", arguments={"url": "https://x"})]
        )
        executor = RecordingExecutor()

        report = AgentRuntime(model=model, registry=registry, executor=executor, max_steps=1).run(
            "افتح صفحة", task_id="runtime-network-disabled"
        )

        self.assertNotIn("read_url", model.calls[0]["available_tools"])
        self.assertIn("network access is disabled", report["history"][1]["error"])
        self.assertEqual(executor.calls, [])

    def test_network_tool_executes_only_when_runtime_network_flag_is_explicit(self):
        registry = ToolRegistry()
        registry.register(
            ToolSpec.create(
                "read_url",
                "1.0",
                "Read a public page",
                required_arguments=("url",),
                allowed_arguments=("url",),
                network_access=True,
            )
        )
        model = ScriptedModel(
            [
                ModelDecision("tool_call", tool_name="read_url", arguments={"url": "https://x"}),
                ModelDecision("finish", evidence=("read_url",)),
            ]
        )
        executor = RecordingExecutor()

        report = AgentRuntime(
            model=model, registry=registry, executor=executor, allow_network=True
        ).run("افتح صفحة", task_id="runtime-network-enabled")

        self.assertEqual(report["status"], "succeeded")
        self.assertIn("read_url", model.calls[0]["available_tools"])
        self.assertEqual(executor.network_flags, [True])

    def test_finish_cannot_claim_evidence_not_returned_by_tool(self):
        model = ScriptedModel(
            [
                ModelDecision("tool_call", tool_name="record", arguments={"value": "ok"}),
                ModelDecision("finish", evidence=("imagined success",)),
            ]
        )
        report = AgentRuntime(
            model=model,
            registry=self._record_registry(),
            executor=RecordingExecutor(),
        ).run("نفذ وسجل", task_id="runtime-fabricated-evidence")

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["evidence"], [])

    def test_external_side_effect_waits_without_raising_name_error(self):
        model = ScriptedModel(
            [ModelDecision("tool_call", tool_name="publish", arguments={"value": "x"})]
        )
        registry = ToolRegistry()
        registry.register(
            ToolSpec.create(
                "publish",
                "1.0",
                "Publish externally",
                required_arguments=("value",),
                allowed_arguments=("value",),
                risk=ToolRisk.EXTERNAL_SIDE_EFFECT,
            )
        )
        executor = RecordingExecutor()
        runtime = AgentRuntime(
            model=model,
            registry=registry,
            executor=executor,
            approval=lambda _call: False,
        )

        report = runtime.run("انشر بعد موافقة", task_id="runtime-approval")

        self.assertEqual(report["status"], "waiting_approval")
        self.assertEqual(report["state"]["state"], AgentState.WAITING_APPROVAL.value)
        self.assertEqual(report["audit"][-1]["metadata"], {"tool": "publish"})
        self.assertEqual(executor.calls, [])

    def test_unknown_tool_is_recorded_and_bounded(self):
        model = ScriptedModel([ModelDecision("tool_call", tool_name="missing") for _ in range(2)])
        runtime = AgentRuntime(
            model=model,
            registry=ToolRegistry(),
            executor=RecordingExecutor(),
            max_steps=2,
        )

        report = runtime.run("استخدم أداة غير موجودة", task_id="runtime-unknown")

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["state"]["state"], AgentState.FAILED.value)
        self.assertEqual(len(report["history"]), 4)
        self.assertIn("unknown tool: missing", report["history"][1]["error"])

    def test_builtin_registry_and_executor_complete_a_local_write(self):
        with tempfile.TemporaryDirectory() as workspace:
            registry, executor = default_registry_and_executor(Path(workspace))
            model = ScriptedModel(
                [
                    ModelDecision(
                        "tool_call",
                        tool_name="write_artifact",
                        arguments={"path": "result.txt", "content": "تم"},
                    ),
                    ModelDecision("finish", evidence=("result.txt",)),
                ]
            )
            runtime = AgentRuntime(model=model, registry=registry, executor=executor)

            report = runtime.run("اكتب نتيجة محلية", task_id="runtime-builtin")

        self.assertEqual(report["status"], "succeeded")
        self.assertTrue(report["history"][1]["observation"]["ok"])

    def test_runtime_persists_start_and_result_events_in_episodic_memory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.json"
            memory = PersistentMemory(path)
            model = ScriptedModel(
                [
                    ModelDecision("tool_call", tool_name="record", arguments={"value": "ok"}),
                    ModelDecision("finish", evidence=("record",)),
                ]
            )
            runtime = AgentRuntime(
                model=model,
                registry=self._record_registry(),
                executor=RecordingExecutor(),
                memory=memory,
            )

            report = runtime.run("اختبر الذاكرة", task_id="runtime-memory")

            self.assertEqual(report["status"], "succeeded")
            self.assertEqual(len(report["memory_ids"]), 2)
            restored = PersistentMemory(path)
            restored.load()
            records = restored.list(kind=MemoryKind.EPISODIC)
            self.assertEqual(len(records), 2)
            self.assertTrue(all(record.source == "runtime:runtime-memory" for record in records))
            self.assertIn('"event": "task_started"', records[0].content)
            self.assertIn('"event": "task_succeeded"', records[1].content)


if __name__ == "__main__":
    unittest.main()
