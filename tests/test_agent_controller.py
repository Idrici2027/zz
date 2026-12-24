import tempfile
import unittest
from pathlib import Path

from agentz import AgentController, AgentState
from agentz.checkpoint_store import CheckpointStore, ExecutionCheckpoint, ExecutionCheckpointStore
from agentz.decision import DecisionEngine
from agentz.execution import ExecutionEngine, StepStatus
from agentz.executor import default_registry_and_executor
from agentz.memory import MemoryKind, PersistentMemory
from agentz.orchestration import RequestExecutor, ToolBinding
from agentz.reasoning import Fact, Rule
from agentz.runtime import ToolObservation
from agentz.tools import (
    ToolRegistry,
    ToolRetryPolicy,
    ToolRisk,
    ToolSpec,
    ToolVerificationContract,
    VerificationContractKind,
)
from agentz.verification import VerificationStatus
from agentz.runtime import ModelDecision


class AgentControllerTests(unittest.TestCase):
    def test_successful_agent_lifecycle_persists_state_and_memory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root / "workspace")
            memory = PersistentMemory(root / "memory.json")
            state_store = CheckpointStore(root / "state.json")
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                ),
                checkpoint_store=state_store,
                memory=memory,
            )

            report = controller.run(
                "اكتب ملف النتيجة",
                task_id="agent-1",
                bindings={
                    "step-001": ToolBinding(
                        "write_artifact", {"path": "result.txt", "content": "تم"}
                    ),
                    "step-002": ToolBinding("list_workspace", {}),
                },
            )

            self.assertEqual(report.task.state, AgentState.SUCCEEDED)
            self.assertEqual(report.request.status, StepStatus.SUCCEEDED.value)
            self.assertEqual(state_store.load().get_task("agent-1").state, AgentState.SUCCEEDED)
            events = memory.list(kind=MemoryKind.EPISODIC)
            self.assertEqual(len(events), 2)
            self.assertIn("task_finished", events[-1].content)

    def test_unclear_request_fails_closed_and_never_enters_tools(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root / "workspace")
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                )
            )

            report = controller.run("ساعدني", task_id="agent-unclear", bindings={})

            self.assertEqual(report.task.state, AgentState.FAILED)
            self.assertIsNone(report.request.execution)

    def test_unknown_task_requires_evidence_and_resolves_without_reexecution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root / "workspace")
            execution_store = ExecutionCheckpointStore(root / "execution.json")
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                    checkpoint_store=execution_store,
                ),
                checkpoint_store=CheckpointStore(root / "state.json"),
            )
            controller.state.create_task("goal", task_id="unknown-task")
            controller.state.transition("unknown-task", AgentState.READY, reason="ready")
            controller.state.transition("unknown-task", AgentState.PLANNING, reason="planning")
            controller.state.transition("unknown-task", AgentState.EXECUTING, reason="executing")
            controller.state.transition("unknown-task", AgentState.UNKNOWN, reason="crash")
            execution_store.save(
                ExecutionCheckpoint("unknown-task", "plan", (), active_step="step-001")
            )
            with self.assertRaises(ValueError):
                controller.resolve_unknown("unknown-task", succeeded=True)
            resolved = controller.resolve_unknown(
                "unknown-task", succeeded=True, evidence="user checked result"
            )
            self.assertEqual(resolved.state, AgentState.SUCCEEDED)
            self.assertEqual(execution_store.load().status, "succeeded")

    def test_repeated_terminal_task_id_replays_without_creating_or_executing_again(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, builtin = default_registry_and_executor(root / "workspace")

            class RecordingExecutor:
                def __init__(self, wrapped):
                    self.wrapped = wrapped
                    self.calls = []

                def execute(self, call):
                    self.calls.append(call.tool_name)
                    return self.wrapped.execute(call)

            recording = RecordingExecutor(builtin)
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=recording,
                    checkpoint_store=ExecutionCheckpointStore(root / "execution.json"),
                ),
                checkpoint_store=CheckpointStore(root / "state.json"),
            )
            bindings = {
                "step-001": ToolBinding(
                    "write_artifact", {"path": "result.txt", "content": "once"}
                ),
                "step-002": ToolBinding("list_workspace", {}),
            }

            first = controller.run("اكتب ملف النتيجة", task_id="same-task", bindings=bindings)
            replay = controller.run("اكتب ملف النتيجة", task_id="same-task", bindings=bindings)

            self.assertEqual(first.task.state, AgentState.SUCCEEDED)
            self.assertEqual(replay.task.state, AgentState.SUCCEEDED)
            self.assertTrue(replay.request.replayed)
            self.assertEqual(recording.calls, ["write_artifact", "list_workspace"])

    def test_autonomous_run_selects_local_tool_and_completes_arabic_goal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root / "workspace")
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                )
            )

            report = controller.run_autonomous(
                "اكتب ملف النتيجة",
                task_id="autonomous-1",
            )

            self.assertEqual(report.task.state, AgentState.SUCCEEDED)
            self.assertEqual(report.request.status, StepStatus.SUCCEEDED.value)
            self.assertTrue((root / "workspace" / "result.txt").exists())

    def test_autonomous_web_access_requires_explicit_network_enablement(self):
        url = "https://example.org/article"
        with tempfile.TemporaryDirectory() as directory:
            registry, executor = default_registry_and_executor(Path(directory) / "workspace")
            calls = []

            def fake_read_url(arguments):
                calls.append(arguments["url"])
                return ToolObservation(
                    True,
                    "read public page",
                    {"url": arguments["url"], "body": "test page"},
                    (arguments["url"],),
                )

            executor.handlers["read_url"] = fake_read_url
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                )
            )

            denied = controller.run_autonomous(f"افتح {url}", task_id="web-denied")
            calls_after_denial = list(calls)
            enabled = controller.run_autonomous(
                f"افتح {url}", task_id="web-enabled", allow_network=True
            )

            self.assertEqual(denied.task.state, AgentState.FAILED)
            self.assertEqual(calls_after_denial, [])
            self.assertEqual(enabled.task.state, AgentState.SUCCEEDED)
            self.assertTrue(calls)
            self.assertTrue(all(call == url for call in calls))

    def test_injected_local_model_drives_the_official_autonomous_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root / "workspace")

            class RecordingLocalModel:
                model_name = "test-local-model"
                is_local = True

                def __init__(self):
                    self.available_tools = ()

                def decide(self, *, goal, history, available_tools):
                    self.available_tools = available_tools
                    return ModelDecision(
                        "tool_call",
                        rationale=f"local decision for: {goal}",
                        tool_name="write_artifact",
                        arguments={"path": "model.txt", "content": "local"},
                    )

            model = RecordingLocalModel()
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                ),
                local_model=model,
            )
            report = controller.run_autonomous("اكتب ملف النموذج", task_id="model-injected")

            self.assertEqual(report.task.state, AgentState.SUCCEEDED)
            self.assertEqual(model.available_tools, registry.available_names())
            self.assertEqual(
                (root / "workspace" / "model.txt").read_text(encoding="utf-8"), "local"
            )

    def test_controller_rejects_model_without_explicit_local_declaration(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, executor = default_registry_and_executor(Path(directory) / "workspace")
            request_executor = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=executor,
            )

            class NonLocalModel:
                model_name = "unclassified-model"
                is_local = False

            with self.assertRaisesRegex(ValueError, "is_local=True"):
                AgentController(request_executor=request_executor, local_model=NonLocalModel())

    def test_reasoning_block_reaches_controller_and_prevents_tools(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root / "workspace")
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                )
            )

            report = controller.run(
                "اكتب ملف النتيجة",
                task_id="agent-blocked",
                facts=[Fact("risk", "high", source="policy")],
                rules=[
                    Rule(
                        "block_high_risk",
                        (("risk", "high"),),
                        Fact("decision", "blocked", source="rule:block_high_risk"),
                    )
                ],
                bindings={
                    "step-001": ToolBinding(
                        "write_artifact", {"path": "result.txt", "content": "must not write"}
                    )
                },
            )

            self.assertEqual(report.task.state, AgentState.FAILED)
            self.assertIsNone(report.request.execution)
            self.assertFalse((root / "workspace" / "result.txt").exists())
            self.assertTrue(report.request.decision.reasoning.has("decision", "blocked"))

    def test_external_effect_stops_at_approval_state(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, executor = default_registry_and_executor(directory)
            from agentz.tools import ToolRisk, ToolSpec

            registry.register(
                ToolSpec.create(
                    "publish_result",
                    "1.0",
                    "Publish externally",
                    required_arguments=("value",),
                    allowed_arguments=("value",),
                    risk=ToolRisk.EXTERNAL_SIDE_EFFECT,
                )
            )
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                )
            )

            report = controller.run(
                "انشر النتيجة",
                task_id="agent-approval",
                bindings={"step-001": ToolBinding("publish_result", {"value": "x"})},
            )

            self.assertEqual(report.task.state, AgentState.WAITING_APPROVAL)
            self.assertEqual(report.request.status, StepStatus.WAITING_APPROVAL.value)

    def test_reject_approval_transitions_task_to_failed_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root / "workspace")
            from agentz.tools import ToolRisk, ToolSpec

            registry.register(
                ToolSpec.create(
                    "publish_result",
                    "1.0",
                    "Publish externally",
                    required_arguments=("value",),
                    allowed_arguments=("value",),
                    risk=ToolRisk.EXTERNAL_SIDE_EFFECT,
                )
            )
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                ),
                checkpoint_store=CheckpointStore(root / "state.json"),
            )
            controller.run(
                "انشر النتيجة",
                task_id="agent-reject",
                bindings={"step-001": ToolBinding("publish_result", {"value": "x"})},
            )

            rejected = controller.reject_approval("agent-reject")

            self.assertEqual(rejected.state, AgentState.FAILED)
            self.assertEqual(controller.state.get_task("agent-reject").state, AgentState.FAILED)

    def test_approved_resume_transitions_through_execution_and_observation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            url = "https://example.org/published"
            url_contract = ToolVerificationContract.create(
                "published-url", "1.0", VerificationContractKind.URL
            )
            registry = ToolRegistry()
            registry.register(
                ToolSpec.create(
                    "publish_result",
                    "1.0",
                    "Publish a result to an external destination",
                    required_arguments=("url",),
                    allowed_arguments=("url",),
                    risk=ToolRisk.EXTERNAL_SIDE_EFFECT,
                    retry_policy=ToolRetryPolicy.NEVER,
                    verification_contract=url_contract,
                    argument_types={"url": "string"},
                )
            )
            registry.register(
                ToolSpec.create(
                    "read_url",
                    "1.0",
                    "Read back the published destination",
                    required_arguments=("url",),
                    allowed_arguments=("url",),
                    risk=ToolRisk.LOCAL_READ,
                    retry_policy=ToolRetryPolicy.SAFE,
                    verification_contract=url_contract,
                    argument_types={"url": "string"},
                )
            )

            class RecordingExecutor:
                def __init__(self):
                    self.calls = []

                def execute(self, call):
                    self.calls.append(call.tool_name)
                    return ToolObservation(
                        True,
                        f"{call.tool_name} completed",
                        evidence=(call.arguments["url"],),
                    )

            executor = RecordingExecutor()
            bindings = {
                "step-001": ToolBinding("publish_result", {"url": url}),
                "step-002": ToolBinding("read_url", {"url": url}),
            }
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                    checkpoint_store=ExecutionCheckpointStore(root / "execution.json"),
                ),
                checkpoint_store=CheckpointStore(root / "state.json"),
            )
            first = controller.run(
                f"انشر النتيجة على {url}",
                task_id="approval-resume",
                bindings=bindings,
            )
            self.assertEqual(executor.calls, [])

            def approved(_step):
                return True

            resumed = controller.run(
                f"انشر النتيجة على {url}",
                task_id="approval-resume",
                bindings=bindings,
                approval=approved,
                resume=True,
            )

            self.assertEqual(first.task.state, AgentState.WAITING_APPROVAL)
            self.assertEqual(first.request.status, StepStatus.WAITING_APPROVAL.value)
            self.assertEqual(executor.calls, ["publish_result", "read_url"])
            self.assertEqual(resumed.task.state, AgentState.SUCCEEDED)
            self.assertEqual(resumed.request.verification.status, VerificationStatus.VERIFIED)
            transitions = [
                (event.from_state, event.to_state)
                for event in controller.state.events("approval-resume")
                if event.from_state is not None
            ]
            self.assertEqual(
                transitions[-4:],
                [
                    (AgentState.EXECUTING, AgentState.WAITING_APPROVAL),
                    (AgentState.WAITING_APPROVAL, AgentState.EXECUTING),
                    (AgentState.EXECUTING, AgentState.OBSERVING),
                    (AgentState.OBSERVING, AgentState.SUCCEEDED),
                ],
            )


if __name__ == "__main__":
    unittest.main()
