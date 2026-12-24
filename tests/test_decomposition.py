"""Acceptance tests for goal decomposition and dependency construction."""

import unittest

from agentz.decomposition import GoalDecomposer


class GoalDecompositionTests(unittest.TestCase):
    def setUp(self):
        self.decomposer = GoalDecomposer()

    def test_arabic_sequence_becomes_ordered_dag(self):
        result = self.decomposer.decompose_text(
            "أنشئ تقريرًا ثم راجعه ثم احفظه بحيث يكون الملف موجودًا",
            goal_id="goal-1",
        )
        self.assertEqual(result.plan.step_ids(), ("step-001", "step-002", "step-003", "step-004"))
        self.assertEqual(result.plan.steps[1].prerequisites, ("step-001",))
        self.assertEqual(result.plan.steps[2].prerequisites, ("step-002",))
        self.assertEqual(result.plan.steps[3].prerequisites, ("step-003",))
        self.assertEqual(
            result.plan.steps[-1].action, "Verify success conditions: يكون الملف موجودًا"
        )

    def test_sensitive_clause_requires_approval_but_is_not_executed(self):
        result = self.decomposer.decompose_text("أنشئ ملفًا ثم ارفعه إلى المنصة")
        self.assertFalse(result.plan.steps[0].requires_approval)
        self.assertTrue(result.plan.steps[1].requires_approval)
        self.assertFalse(result.plan.steps[-1].requires_approval)

    def test_single_clause_gets_explicit_verification_step(self):
        result = self.decomposer.decompose_text("اقرأ ملف التقرير")
        self.assertEqual(len(result.plan.steps), 2)
        self.assertEqual(result.plan.steps[0].step_id, "step-001")
        self.assertEqual(result.plan.steps[1].prerequisites, ("step-001",))
        self.assertTrue(any("verification" in warning for warning in result.warnings))

    def test_next_ready_steps_respect_dependencies(self):
        result = self.decomposer.decompose_text("ابحث عن البيانات ثم حللها")
        self.assertEqual(result.plan.next_ready_steps()[0].step_id, "step-001")
        self.assertEqual(
            result.plan.next_ready_steps(["step-001"])[0].step_id,
            "step-002",
        )

    def test_output_is_json_compatible(self):
        result = self.decomposer.decompose_text("خطط لمهمة")
        payload = result.to_dict()
        self.assertEqual(payload["goal"]["goal_id"], result.goal.goal_id)
        self.assertEqual(len(payload["plan"]["steps"]), len(result.plan.steps))


if __name__ == "__main__":
    unittest.main()
