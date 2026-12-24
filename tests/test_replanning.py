"""Acceptance tests for bounded failure recovery and replanning."""

import unittest

from agentz.decomposition import GoalDecomposer
from agentz.replanning import (
    FailureClass,
    FallbackStep,
    RecoveryAction,
    ReplanningEngine,
)


class ReplanningTests(unittest.TestCase):
    def setUp(self):
        self.engine = ReplanningEngine(max_retries=2)
        self.plan = (
            GoalDecomposer()
            .decompose_text(
                "أنشئ ملفًا ثم راجعه ثم احفظه",
                goal_id="goal-1",
            )
            .plan
        )

    def test_transient_failure_gets_bounded_retry(self):
        decision = self.engine.replan(
            self.plan,
            failed_step_id="step-002",
            reason="temporary timeout",
            attempt=0,
        )
        self.assertEqual(decision.failure_class, FailureClass.TRANSIENT)
        self.assertEqual(decision.action, RecoveryAction.RETRY)
        self.assertEqual(decision.attempt, 1)
        self.assertIs(decision.plan, self.plan)

    def test_retry_limit_stops_instead_of_looping_forever(self):
        decision = self.engine.replan(
            self.plan,
            failed_step_id="step-002",
            reason="temporary timeout",
            attempt=2,
        )
        self.assertEqual(decision.action, RecoveryAction.STOP)

    def test_explicit_fallback_preserves_dependencies(self):
        decision = self.engine.replan(
            self.plan,
            failed_step_id="step-002",
            reason="unsupported format",
            fallback=FallbackStep("راجع الملف بطريقة بديلة"),
        )
        self.assertEqual(decision.action, RecoveryAction.REPLACE_STEP)
        self.assertEqual(decision.plan.steps[1].step_id, "step-002-fallback-1")
        self.assertEqual(decision.plan.steps[2].prerequisites, ("step-002-fallback-1",))

    def test_approval_failure_waits_without_replanning(self):
        decision = self.engine.replan(
            self.plan,
            failed_step_id="step-002",
            reason="permission approval required",
        )
        self.assertEqual(decision.action, RecoveryAction.WAITING_APPROVAL)
        self.assertIsNone(decision.plan)

    def test_unknown_failure_stops_safely(self):
        decision = self.engine.replan(
            self.plan,
            failed_step_id="step-002",
            reason="adapter returned an unexplained result",
        )
        self.assertEqual(decision.failure_class, FailureClass.UNKNOWN)
        self.assertEqual(decision.action, RecoveryAction.STOP)

    def test_unknown_step_and_empty_reason_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown failed step"):
            self.engine.replan(self.plan, failed_step_id="missing", reason="failed")
        with self.assertRaisesRegex(ValueError, "reason"):
            self.engine.replan(self.plan, failed_step_id="step-001", reason=" ")


if __name__ == "__main__":
    unittest.main()
