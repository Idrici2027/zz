"""Acceptance tests for the local AGENT Z state engine."""

from datetime import datetime, timezone
import json
import unittest

from agentz.state_engine import AgentState, StateEngine, StateTransitionError


class StateEngineTests(unittest.TestCase):
    def setUp(self):
        self.tick = 0

        def clock():
            self.tick += 1
            return datetime(2026, 12, 21, 19, 0, self.tick, tzinfo=timezone.utc)

        self.engine = StateEngine(clock=clock)

    def test_creation_is_explicit_and_audited(self):
        task = self.engine.create_task("  Test a local goal  ", task_id="task-1")
        self.assertEqual(task.goal, "Test a local goal")
        self.assertEqual(task.state, AgentState.CREATED)
        self.assertEqual(task.version, 0)
        events = self.engine.events("task-1")
        self.assertEqual(len(events), 1)
        self.assertIsNone(events[0].from_state)
        self.assertEqual(events[0].to_state, AgentState.CREATED)

    def test_valid_lifecycle_records_previous_state(self):
        self.engine.create_task("goal", task_id="task-1")
        self.engine.transition("task-1", AgentState.READY, reason="validated_goal")
        self.engine.transition("task-1", AgentState.PLANNING, reason="start_planning")
        self.engine.transition("task-1", AgentState.EXECUTING, reason="plan_approved")
        task = self.engine.transition("task-1", AgentState.OBSERVING, reason="action_finished")
        self.assertEqual(task.state, AgentState.OBSERVING)
        self.assertEqual(task.version, 4)
        self.assertEqual(
            [(event.from_state, event.to_state) for event in self.engine.events("task-1")],
            [
                (None, AgentState.CREATED),
                (AgentState.CREATED, AgentState.READY),
                (AgentState.READY, AgentState.PLANNING),
                (AgentState.PLANNING, AgentState.EXECUTING),
                (AgentState.EXECUTING, AgentState.OBSERVING),
            ],
        )

    def test_invalid_transition_and_empty_reason_are_rejected(self):
        self.engine.create_task("goal", task_id="task-1")
        with self.assertRaises(StateTransitionError):
            self.engine.transition("task-1", AgentState.EXECUTING, reason="skip planning")
        with self.assertRaises(StateTransitionError):
            self.engine.transition("task-1", AgentState.READY, reason=" ")
        self.assertEqual(self.engine.get_task("task-1").state, AgentState.CREATED)

    def test_cancellation_is_bounded_and_terminal(self):
        self.engine.create_task("goal", task_id="task-1")
        task = self.engine.cancel("task-1")
        self.assertEqual(task.state, AgentState.CANCELLED)
        with self.assertRaises(StateTransitionError):
            self.engine.transition("task-1", AgentState.READY, reason="restart")

    def test_unknown_result_is_audited_and_can_be_resolved_or_cancelled(self):
        self.engine.create_task("goal", task_id="task-1")
        self.engine.transition("task-1", AgentState.READY, reason="ready")
        self.engine.transition("task-1", AgentState.PLANNING, reason="plan")
        self.engine.transition("task-1", AgentState.EXECUTING, reason="execute")
        self.engine.transition("task-1", AgentState.UNKNOWN, reason="effect_unconfirmed")
        self.assertEqual(self.engine.get_task("task-1").state, AgentState.UNKNOWN)
        self.engine.transition("task-1", AgentState.CANCELLED, reason="user_stopped")
        self.assertEqual(self.engine.get_task("task-1").state, AgentState.CANCELLED)

    def test_checkpoint_round_trip_preserves_state_and_events(self):
        self.engine.create_task("goal", task_id="task-1", context={"priority": "normal"})
        self.engine.transition("task-1", AgentState.READY, reason="ready")
        self.engine.transition("task-1", AgentState.PLANNING, reason="plan")
        checkpoint = self.engine.checkpoint()
        restored = StateEngine.from_checkpoint(json.loads(self.engine.checkpoint_json()))
        self.assertEqual(restored.checkpoint(), checkpoint)
        self.assertEqual(restored.get_task("task-1").state, AgentState.PLANNING)
        self.assertEqual(len(restored.events("task-1")), 3)

    def test_checkpoint_rejects_tampered_version(self):
        self.engine.create_task("goal", task_id="task-1")
        checkpoint = self.engine.checkpoint()
        checkpoint["tasks"][0]["version"] = 99
        with self.assertRaises(ValueError):
            StateEngine.from_checkpoint(checkpoint)

    def test_empty_goal_and_unknown_task_are_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.create_task("  ")
        with self.assertRaises(KeyError):
            self.engine.get_task("missing")


if __name__ == "__main__":
    unittest.main()
