"""Acceptance tests for bounded local task management."""

import unittest
from pathlib import Path
import tempfile

from agentz.agent_controller import AgentController
from agentz.checkpoint_store import CheckpointStore
from agentz.decision import DecisionEngine
from agentz.execution import ExecutionEngine
from agentz.executor import default_registry_and_executor
from agentz.orchestration import RequestExecutor
from agentz.state_engine import AgentState, StateEngine, StateTransitionError
from agentz.task_manager import TaskManager


class TaskManagerTests(unittest.TestCase):
    def test_priority_and_bounded_claiming(self):
        manager = TaskManager(StateEngine(), max_active=1)
        low = manager.submit("low", task_id="low", priority=1)
        high = manager.submit("high", task_id="high", priority=5)
        self.assertEqual(manager.queued(), (high, low))

        claimed = manager.claim_next()
        self.assertIsNotNone(claimed)
        self.assertEqual(claimed.task.task_id, "high")
        self.assertEqual(claimed.task.state, AgentState.READY)
        self.assertIsNone(manager.claim_next())
        self.assertEqual(manager.active_task_ids(), ("high",))

    def test_same_priority_is_fifo_and_tasks_keep_isolated_identity(self):
        state = StateEngine()
        manager = TaskManager(state, max_active=2)
        first = manager.submit("first", task_id="first", priority=2)
        second = manager.submit("second", task_id="second", priority=2)

        self.assertEqual(manager.claim_next().task.task_id, first.task.task_id)
        self.assertEqual(manager.claim_next().task.task_id, second.task.task_id)
        self.assertEqual(state.get_task("first").goal, "first")
        self.assertEqual(state.get_task("second").goal, "second")

    def test_queued_cancellation_does_not_consume_active_slot(self):
        state = StateEngine()
        manager = TaskManager(state)
        manager.submit("cancel me", task_id="cancel-me")
        cancelled = manager.cancel("cancel-me")

        self.assertEqual(cancelled.state, AgentState.CANCELLED)
        self.assertEqual(manager.active_task_ids(), ())
        self.assertIsNone(manager.claim_next())

    def test_active_task_must_be_terminal_before_release(self):
        state = StateEngine()
        manager = TaskManager(state)
        manager.submit("run", task_id="run")
        manager.claim_next()

        with self.assertRaises(ValueError):
            manager.release("run")
        with self.assertRaises(StateTransitionError):
            state.transition("run", AgentState.SUCCEEDED, reason="skip_observation")

        state.transition("run", AgentState.PLANNING, reason="begin_planning")
        state.transition("run", AgentState.EXECUTING, reason="execute")
        state.transition("run", AgentState.OBSERVING, reason="observe")
        state.transition("run", AgentState.SUCCEEDED, reason="verified")
        released = manager.release("run")
        self.assertEqual(released.state, AgentState.SUCCEEDED)
        self.assertEqual(manager.active_task_ids(), ())

    def test_cancel_terminal_task_is_rejected_without_mutating_it(self):
        state = StateEngine()
        manager = TaskManager(state)
        manager.submit("done", task_id="done")
        state.transition("done", AgentState.READY, reason="ready")
        state.transition("done", AgentState.PLANNING, reason="plan")
        state.transition("done", AgentState.FAILED, reason="failed")

        with self.assertRaises(ValueError):
            manager.cancel("done")
        self.assertEqual(state.get_task("done").state, AgentState.FAILED)

    def test_sequence_continues_after_state_restore(self):
        state = StateEngine()
        manager = TaskManager(state)
        manager.submit("old", task_id="old")
        restored = StateEngine.from_checkpoint(state.checkpoint())
        restored_manager = TaskManager(restored)
        task = restored_manager.submit("new", task_id="new")

        self.assertGreater(task.sequence, 0)
        self.assertEqual(restored_manager.claim_next().task.task_id, "old")

    def test_restored_active_task_resumes_before_queued_work(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = StateEngine()
            manager = TaskManager(state, max_active=1)
            manager.submit("اكتب ملف resumed.txt", task_id="resumed")
            manager.submit("queued task", task_id="queued")
            manager.claim_next()

            state_store = CheckpointStore(root / "state.json")
            state_store.save(state)
            restored = state_store.load()
            restored_manager = TaskManager(restored, max_active=1)
            self.assertEqual(restored_manager.active_task_ids(), ("resumed",))
            self.assertIsNone(restored_manager.claim_next())

            registry, executor = default_registry_and_executor(root / "workspace")
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                ),
                state=restored,
                checkpoint_store=state_store,
            )
            report = restored_manager.resume_active("resumed", controller.run_autonomous)

            self.assertEqual(report.task.state, AgentState.SUCCEEDED)
            self.assertTrue((root / "workspace" / "resumed.txt").exists())
            self.assertEqual(restored_manager.active_task_ids(), ())
            self.assertEqual(restored_manager.claim_next().task.task_id, "queued")

    def test_restored_active_tasks_cannot_exceed_configured_capacity(self):
        state = StateEngine()
        original = TaskManager(state, max_active=2)
        original.submit("first", task_id="first")
        original.submit("second", task_id="second")
        original.claim_next()
        original.claim_next()
        restored = StateEngine.from_checkpoint(state.checkpoint())

        with self.assertRaisesRegex(ValueError, "more active tasks"):
            TaskManager(restored, max_active=1)

    def test_dispatch_runs_autonomous_controller_and_releases_terminal_task(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = StateEngine()
            manager = TaskManager(state)
            registry, executor = default_registry_and_executor(root / "workspace")
            controller = AgentController(
                request_executor=RequestExecutor(
                    decision=DecisionEngine(),
                    execution=ExecutionEngine(),
                    registry=registry,
                    tool_executor=executor,
                ),
                state=state,
            )
            manager.submit("اكتب ملف queued.txt", task_id="queued")

            report = manager.dispatch_next(controller.run_autonomous)

            self.assertEqual(report.task.task_id, "queued")
            self.assertEqual(report.task.state, AgentState.SUCCEEDED)
            self.assertEqual(manager.active_task_ids(), ())
            self.assertTrue((root / "workspace" / "queued.txt").exists())

    def test_dispatch_failure_cancels_task_and_does_not_block_next_task(self):
        state = StateEngine()
        manager = TaskManager(state)
        manager.submit("first", task_id="first", priority=2)
        manager.submit("second", task_id="second", priority=1)

        def failing_runner(_goal, *, task_id):
            self.assertEqual(task_id, "first")
            raise RuntimeError("runner failed")

        with self.assertRaises(RuntimeError):
            manager.dispatch_next(failing_runner)
        self.assertEqual(state.get_task("first").state, AgentState.CANCELLED)
        self.assertEqual(manager.active_task_ids(), ())
        self.assertEqual(manager.claim_next().task.task_id, "second")


if __name__ == "__main__":
    unittest.main()
