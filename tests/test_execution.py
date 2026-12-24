"""Acceptance tests for bounded plan execution and progress monitoring."""

import unittest
import time

from agentz.decomposition import GoalDecomposer
from agentz.execution import (
    CancellationToken,
    ExecutionEngine,
    StepObservation,
    StepStatus,
)


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.engine = ExecutionEngine()
        self.plan = (
            GoalDecomposer()
            .decompose_text(
                "أنشئ ملفًا ثم راجعه",
                goal_id="goal-1",
            )
            .plan
        )

    def test_successful_runner_emits_progress_and_evidence(self):
        events = []

        def runner(step, _token):
            return StepObservation(True, f"done: {step.step_id}", (step.step_id,))

        report = self.engine.execute(self.plan, runner, on_progress=events.append)
        self.assertEqual(report.status, StepStatus.SUCCEEDED)
        self.assertEqual(len(report.steps), 3)
        self.assertEqual(report.steps[-1].status, StepStatus.SUCCEEDED)
        self.assertEqual([event.sequence for event in events], list(range(1, len(events) + 1)))

    def test_failed_step_stops_and_cancels_remaining_steps(self):
        calls = []

        def runner(step, _token):
            calls.append(step.step_id)
            return StepObservation(step.step_id == "step-001", "result")

        report = self.engine.execute(self.plan, runner)
        self.assertEqual(report.status, StepStatus.FAILED)
        self.assertEqual(calls, ["step-001", "step-002"])
        self.assertEqual(report.steps[1].status, StepStatus.FAILED)
        self.assertEqual(report.steps[2].status, StepStatus.CANCELLED)

    def test_sensitive_step_waits_without_approval(self):
        plan = GoalDecomposer().decompose_text("أنشئ ملفًا ثم ارفعه").plan
        report = self.engine.execute(
            plan,
            lambda _step, _token: StepObservation(True, "done"),
        )
        self.assertEqual(report.status, StepStatus.WAITING_APPROVAL)
        self.assertEqual(report.steps[1].status, StepStatus.WAITING_APPROVAL)

    def test_cancellation_is_cooperative_before_next_step(self):
        token = CancellationToken()

        def runner(step, _token):
            token.cancel()
            return StepObservation(True, f"done: {step.step_id}")

        report = self.engine.execute(self.plan, runner, cancellation=token)
        self.assertEqual(report.status, StepStatus.CANCELLED)
        self.assertEqual(report.steps[1].status, StepStatus.CANCELLED)

    def test_report_is_json_compatible(self):
        report = self.engine.execute(
            self.plan,
            lambda _step, _token: StepObservation(True, "done"),
        )
        payload = report.to_dict()
        self.assertEqual(payload["plan_id"], "goal-1")
        self.assertIsInstance(payload["events"], list)

    def test_cancellation_during_runner_does_not_report_success(self):
        token = CancellationToken()

        def runner(_step, received_token):
            received_token.cancel()
            return StepObservation(True, "adapter completed too late")

        report = self.engine.execute(self.plan, runner, cancellation=token)

        self.assertEqual(report.status, StepStatus.CANCELLED)
        self.assertEqual(report.steps[0].status, StepStatus.CANCELLED)
        self.assertIn("cancelled", report.steps[0].summary)

    def test_step_timeout_is_recorded_as_failure_and_stops_plan(self):
        engine = ExecutionEngine(step_timeout_seconds=0.001)

        def slow_runner(_step, _token):
            time.sleep(0.01)
            return StepObservation(True, "completed after deadline")

        report = engine.execute(self.plan, slow_runner)

        self.assertEqual(report.status, StepStatus.FAILED)
        self.assertEqual(report.steps[0].status, StepStatus.FAILED)
        self.assertEqual(report.steps[0].summary, "step timeout exceeded")
        self.assertEqual(report.steps[1].status, StepStatus.CANCELLED)

    def test_total_timeout_stops_plan_after_budget_is_exhausted(self):
        calls = []

        def slow_runner(step, _token):
            calls.append(step.step_id)
            time.sleep(0.01)
            return StepObservation(True, "late", (step.step_id,))

        report = self.engine.execute(self.plan, slow_runner, total_timeout_seconds=0.001)

        self.assertEqual(report.status, StepStatus.FAILED)
        self.assertEqual(calls, ["step-001"])
        self.assertEqual(report.steps[0].summary, "execution timeout exceeded")
        self.assertEqual(report.steps[1].status, StepStatus.CANCELLED)

    def test_total_timeout_is_visible_to_running_adapter(self):
        observed = []

        def cooperative_runner(_step, token):
            time.sleep(0.003)
            observed.append(token.is_cancelled)
            return StepObservation(True, "late", ("late",))

        self.engine.execute(self.plan, cooperative_runner, total_timeout_seconds=0.001)

        self.assertEqual(observed, [True])

    def test_optional_evidence_gate_rejects_success_without_evidence(self):
        report = self.engine.execute(
            self.plan,
            lambda _step, _token: StepObservation(True, "claimed complete"),
            require_evidence=True,
        )

        self.assertEqual(report.status, StepStatus.FAILED)
        self.assertEqual(report.steps[0].summary, "success evidence required")


if __name__ == "__main__":
    unittest.main()
