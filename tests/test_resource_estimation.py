"""Acceptance tests for deterministic resource estimation."""

import unittest

from agentz.decomposition import GoalDecomposer
from agentz.resource_estimation import ResourceBudget, ResourceEstimator, RiskLevel


class ResourceEstimationTests(unittest.TestCase):
    def setUp(self):
        self.estimator = ResourceEstimator()
        self.plan = (
            GoalDecomposer()
            .decompose_text(
                "أنشئ ملفًا ثم ارفعه إلى المنصة",
                goal_id="goal-1",
            )
            .plan
        )

    def test_estimates_every_step_and_preserves_sequential_peak(self):
        result = self.estimator.estimate(self.plan)
        self.assertEqual(len(result.steps), 3)
        self.assertGreater(result.total_estimated_seconds, 0)
        self.assertGreater(result.peak_estimated_memory_mb, 0)
        self.assertEqual(result.steps[1].risk, RiskLevel.HIGH)
        self.assertEqual(result.steps[1].risk_score, 3)
        total_memory = sum(item.estimated_memory_mb for item in result.steps)
        self.assertLessEqual(result.peak_estimated_memory_mb, total_memory)

    def test_high_risk_and_approval_are_visible(self):
        plan = GoalDecomposer().decompose_text("احذف الملف", goal_id="goal-2").plan
        result = self.estimator.estimate(plan)
        self.assertEqual(result.steps[0].risk, RiskLevel.HIGH)
        self.assertTrue(result.steps[0].uncertainty >= 0.5)
        self.assertIn("one or more steps have high uncertainty", result.warnings)

    def test_budget_overrun_recommends_safe_options(self):
        result = self.estimator.estimate(
            self.plan,
            ResourceBudget(max_seconds=1, max_memory_mb=1, max_risk_score=1),
        )
        self.assertFalse(result.accepted)
        self.assertEqual(
            result.exceeded_limits,
            ("max_seconds", "max_memory_mb", "max_risk_score"),
        )
        self.assertIn("split_plan", result.options)
        self.assertIn("request_user_approval", result.options)

    def test_estimate_is_json_compatible(self):
        payload = self.estimator.estimate(self.plan).to_dict()
        self.assertEqual(payload["plan_id"], "goal-1")
        self.assertIsInstance(payload["steps"], list)


if __name__ == "__main__":
    unittest.main()
