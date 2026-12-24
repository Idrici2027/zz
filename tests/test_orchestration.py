import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from agentz.decision import DecisionEngine, DecisionStatus
from agentz.execution import ExecutionEngine, StepStatus
from agentz.executor import default_registry_and_executor
from agentz.checkpoint_store import ExecutionCheckpointStore
from agentz.orchestration import RequestExecutor, ToolBinding
from agentz.resource_estimation import ResourceBudget
from agentz.runtime import ToolObservation
from agentz.tools import ToolIdempotency, ToolRetryPolicy


class RequestExecutorTests(unittest.TestCase):
    def test_full_local_cycle_writes_and_verifies_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, tool_executor = default_registry_and_executor(directory)
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=tool_executor,
            )

            report = service.run(
                "اكتب ملف النتيجة",
                bindings={
                    "step-001": ToolBinding(
                        "write_artifact", {"path": "result.txt", "content": "تم التنفيذ"}
                    ),
                    "step-002": ToolBinding("list_workspace", {}),
                },
            )

            self.assertEqual(report.status, StepStatus.SUCCEEDED.value)
            self.assertIsNotNone(report.execution)
            self.assertEqual(report.execution.steps[-1].status, StepStatus.SUCCEEDED)
            self.assertEqual(
                Path(directory, "result.txt").read_text(encoding="utf-8"), "تم التنفيذ"
            )

    def test_request_budget_reaches_execution_engine(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, builtin = default_registry_and_executor(directory)

            class RecordingExecutionEngine(ExecutionEngine):
                def __init__(self):
                    super().__init__()
                    self.total_timeout_seconds = None

                def execute(self, *args, **kwargs):
                    self.total_timeout_seconds = kwargs.get("total_timeout_seconds")
                    return super().execute(*args, **kwargs)

            execution = RecordingExecutionEngine()

            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=execution,
                registry=registry,
                tool_executor=builtin,
            )
            report = service.run(
                "اكتب ملف النتيجة",
                budget=ResourceBudget(max_seconds=100),
                bindings={
                    "step-001": ToolBinding("write_artifact", {"path": "slow.txt", "content": "x"}),
                    "step-002": ToolBinding("list_workspace", {}),
                },
            )
            self.assertEqual(report.status, StepStatus.SUCCEEDED.value)
            self.assertEqual(execution.total_timeout_seconds, 100)

    def test_unregistered_tool_fails_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, tool_executor = default_registry_and_executor(directory)
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=tool_executor,
            )

            report = service.run(
                "اكتب ملف النتيجة",
                bindings={
                    "step-001": ToolBinding("not_registered", {}),
                    "step-002": ToolBinding("list_workspace", {}),
                },
            )

            self.assertEqual(report.status, StepStatus.FAILED.value)
            self.assertIn("unknown tool", report.execution.steps[0].summary)
            self.assertIsNotNone(report.recovery)
            self.assertEqual(report.recovery.action.value, "stop")
            self.assertFalse(Path(directory, "result.txt").exists())

    def test_unclear_or_over_budget_request_does_not_enter_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, tool_executor = default_registry_and_executor(directory)
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=tool_executor,
            )

            unclear = service.run("ساعدني", bindings={})
            deferred = service.run(
                "اكتب ملف النتيجة",
                bindings={},
                budget=ResourceBudget(max_seconds=1),
            )

            self.assertEqual(unclear.decision.status, DecisionStatus.NEEDS_CLARIFICATION)
            self.assertIsNone(unclear.execution)
            self.assertEqual(deferred.decision.status, DecisionStatus.DEFERRED_RESOURCE)
            self.assertIsNone(deferred.execution)

    def test_external_tool_requires_explicit_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, tool_executor = default_registry_and_executor(directory)
            from agentz.tools import ToolRisk, ToolSpec

            registry.register(
                ToolSpec.create(
                    "publish_result",
                    "1.0",
                    "Publish result externally",
                    required_arguments=("value",),
                    allowed_arguments=("value",),
                    risk=ToolRisk.EXTERNAL_SIDE_EFFECT,
                )
            )
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=tool_executor,
            )

            report = service.run(
                "انشر النتيجة",
                bindings={
                    "step-001": ToolBinding("publish_result", {"value": "x"}),
                    "step-002": ToolBinding("list_workspace", {}),
                },
            )

            self.assertEqual(report.status, StepStatus.WAITING_APPROVAL.value)
            self.assertEqual(report.execution.steps[0].status, StepStatus.WAITING_APPROVAL)

    def test_resume_uses_checkpoint_and_does_not_repeat_completed_write(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, builtin = default_registry_and_executor(directory)
            checkpoint_store = ExecutionCheckpointStore(Path(directory) / "execution.json")

            class RecordingExecutor:
                def __init__(self, wrapped):
                    self.wrapped = wrapped
                    self.calls = []

                def execute(self, call):
                    self.calls.append(call.tool_name)
                    return self.wrapped.execute(call)

            recording = RecordingExecutor(builtin)
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=recording,
                checkpoint_store=checkpoint_store,
            )
            first = service.run(
                "اكتب الملف ثم راجعه",
                request_id="resume-1",
                bindings={
                    "step-001": ToolBinding(
                        "write_artifact", {"path": "result.txt", "content": "once"}
                    )
                },
            )
            self.assertEqual(first.status, StepStatus.FAILED.value)
            self.assertEqual(recording.calls, ["write_artifact"])

            second = service.run(
                "اكتب الملف ثم راجعه",
                request_id="resume-1",
                resume=True,
                bindings={
                    "step-001": ToolBinding(
                        "write_artifact", {"path": "result.txt", "content": "must not repeat"}
                    ),
                    "step-002": ToolBinding("list_workspace", {}),
                    "step-003": ToolBinding("list_workspace", {}),
                },
            )
            self.assertEqual(second.status, StepStatus.SUCCEEDED.value)
            self.assertEqual(
                recording.calls, ["write_artifact", "list_workspace", "list_workspace"]
            )
            self.assertEqual(Path(directory, "result.txt").read_text(encoding="utf-8"), "once")

    def test_crash_before_observation_marks_in_flight_and_resume_stops_unknown_tool(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, builtin = default_registry_and_executor(directory)
            original = registry.get("write_artifact")
            registry._tools["write_artifact"] = replace(
                original, idempotency=ToolIdempotency.UNKNOWN
            )
            checkpoint_store = ExecutionCheckpointStore(Path(directory) / "execution.json")

            class CrashingExecutor:
                def execute(self, call):
                    raise SystemExit("simulated process crash")

            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=CrashingExecutor(),
                checkpoint_store=checkpoint_store,
            )
            bindings = {
                "step-001": ToolBinding(
                    "write_artifact", {"path": "result.txt", "content": "once"}
                ),
                "step-002": ToolBinding("list_workspace", {}),
            }
            with self.assertRaises(SystemExit):
                service.run("اكتب ملف النتيجة", request_id="crash-1", bindings=bindings)

            checkpoint = checkpoint_store.load()
            self.assertEqual(checkpoint.status, "in_flight")
            self.assertEqual(checkpoint.active_step, "step-001")
            resumed = service.run(
                "اكتب ملف النتيجة",
                request_id="crash-1",
                resume=True,
                bindings=bindings,
            )
            self.assertEqual(resumed.status, "unknown")
            self.assertTrue(resumed.replayed)
            self.assertFalse(Path(directory, "result.txt").exists())

    def test_terminal_request_is_replayed_without_repeating_tool_effects(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, builtin = default_registry_and_executor(directory)
            checkpoint_store = ExecutionCheckpointStore(Path(directory) / "execution.json")

            class RecordingExecutor:
                def __init__(self, wrapped):
                    self.wrapped = wrapped
                    self.calls = []

                def execute(self, call):
                    self.calls.append(call.tool_name)
                    return self.wrapped.execute(call)

            recording = RecordingExecutor(builtin)
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=recording,
                checkpoint_store=checkpoint_store,
            )
            bindings = {
                "step-001": ToolBinding(
                    "write_artifact", {"path": "result.txt", "content": "once"}
                ),
                "step-002": ToolBinding("list_workspace", {}),
            }

            first = service.run("اكتب ملف النتيجة", request_id="idempotent-1", bindings=bindings)
            replay = service.run("اكتب ملف النتيجة", request_id="idempotent-1", bindings=bindings)

            self.assertEqual(first.status, StepStatus.SUCCEEDED.value)
            self.assertEqual(replay.status, StepStatus.SUCCEEDED.value)
            self.assertTrue(replay.replayed)
            self.assertIsNone(replay.execution)
            self.assertEqual(recording.calls, ["write_artifact", "list_workspace"])

    def test_request_id_cannot_be_reused_for_different_content(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, builtin = default_registry_and_executor(directory)
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=builtin,
                checkpoint_store=ExecutionCheckpointStore(Path(directory) / "execution.json"),
            )
            bindings = {
                "step-001": ToolBinding(
                    "write_artifact", {"path": "result.txt", "content": "once"}
                ),
                "step-002": ToolBinding("list_workspace", {}),
            }
            service.run("اكتب ملف النتيجة", request_id="idempotent-2", bindings=bindings)

            with self.assertRaises(ValueError):
                service.run("اكتب ملفاً مختلفاً", request_id="idempotent-2", bindings=bindings)

    def test_terminal_replay_cannot_cross_network_policy_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, builtin = default_registry_and_executor(directory)
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=builtin,
                checkpoint_store=ExecutionCheckpointStore(Path(directory) / "execution.json"),
            )
            bindings = {
                "step-001": ToolBinding(
                    "write_artifact", {"path": "result.txt", "content": "once"}
                ),
                "step-002": ToolBinding("list_workspace", {}),
            }
            service.run(
                "اكتب ملف النتيجة",
                request_id="network-policy-replay",
                bindings=bindings,
                allow_network=False,
            )

            with self.assertRaisesRegex(ValueError, "different request content"):
                service.run(
                    "اكتب ملف النتيجة",
                    request_id="network-policy-replay",
                    bindings=bindings,
                    allow_network=True,
                )

    def test_transient_failure_retries_safe_tool_once_and_persists_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, builtin = default_registry_and_executor(directory)
            checkpoint_store = ExecutionCheckpointStore(Path(directory) / "execution.json")

            class FlakyExecutor:
                def __init__(self, wrapped):
                    self.wrapped = wrapped
                    self.calls = 0

                def execute(self, call):
                    self.calls += 1
                    if self.calls == 1:
                        return ToolObservation(False, "temporary timeout")
                    return self.wrapped.execute(call)

            flaky = FlakyExecutor(builtin)
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=flaky,
                checkpoint_store=checkpoint_store,
            )
            report = service.run(
                "اكتب ملف النتيجة",
                request_id="retry-1",
                bindings={
                    "step-001": ToolBinding(
                        "write_artifact", {"path": "result.txt", "content": "retry"}
                    ),
                    "step-002": ToolBinding("list_workspace", {}),
                },
            )

            self.assertEqual(report.status, StepStatus.SUCCEEDED.value)
            self.assertEqual(flaky.calls, 3)
            self.assertEqual(checkpoint_store.load().attempts, (("step-001", 1),))

    def test_transient_failure_never_retries_never_or_unknown_tool(self):
        for policy in (ToolRetryPolicy.NEVER, ToolRetryPolicy.UNKNOWN):
            with self.subTest(policy=policy), tempfile.TemporaryDirectory() as directory:
                registry, builtin = default_registry_and_executor(directory)
                original = registry.get("write_artifact")
                registry._tools["write_artifact"] = replace(original, retry_policy=policy)

                class AlwaysTransientFailure:
                    def __init__(self, wrapped):
                        self.wrapped = wrapped
                        self.calls = 0

                    def execute(self, call):
                        self.calls += 1
                        return ToolObservation(False, "temporary timeout")

                flaky = AlwaysTransientFailure(builtin)
                service = RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=flaky,
                )
                report = service.run(
                    "اكتب ملف النتيجة",
                    bindings={
                        "step-001": ToolBinding(
                            "write_artifact", {"path": "result.txt", "content": "no retry"}
                        ),
                        "step-002": ToolBinding("list_workspace", {}),
                    },
                )

                self.assertEqual(report.status, StepStatus.FAILED.value)
                self.assertEqual(flaky.calls, 1)

    def test_tool_without_verification_contract_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, builtin = default_registry_and_executor(directory)
            registry._tools["write_artifact"] = replace(
                registry.get("write_artifact"), verification_contract=None
            )

            class RecordingExecutor:
                def __init__(self, wrapped):
                    self.wrapped = wrapped
                    self.calls = 0

                def execute(self, call):
                    self.calls += 1
                    return self.wrapped.execute(call)

            recording = RecordingExecutor(builtin)
            service = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=recording,
            )
            report = service.run(
                "اكتب ملف النتيجة",
                bindings={
                    "step-001": ToolBinding(
                        "write_artifact", {"path": "result.txt", "content": "blocked"}
                    ),
                    "step-002": ToolBinding("list_workspace", {}),
                },
            )

            self.assertEqual(report.status, StepStatus.FAILED.value)
            self.assertEqual(recording.calls, 0)
            self.assertIn("no verification contract", report.execution.steps[0].summary)
            self.assertFalse(Path(directory, "result.txt").exists())


if __name__ == "__main__":
    unittest.main()
