import unittest

from agentz.decision import DecisionEngine, DecisionStatus
from agentz.resource_estimation import ResourceBudget
from agentz.reasoning import Fact, Rule


class DecisionEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = DecisionEngine()

    def test_arabic_request_becomes_a_ready_non_executing_plan(self):
        report = self.engine.decide(
            "اقرأ الملف /tmp/input.txt ثم اكتب النتيجة بحيث يكون الملف محفوظًا",
            goal_id="decision-ar",
        )

        self.assertEqual(report.status, DecisionStatus.READY)
        self.assertIsNotNone(report.plan)
        self.assertEqual(report.plan.plan.goal_id, "decision-ar")
        self.assertEqual(report.plan.plan.steps[-1].step_id, "step-003")
        self.assertTrue(report.plan.plan.steps[-1].action.startswith("Verify"))
        self.assertIn("no step was executed", " ".join(report.reasons))

    def test_unknown_request_requires_clarification(self):
        report = self.engine.decide("ساعدني")

        self.assertEqual(report.status, DecisionStatus.NEEDS_CLARIFICATION)
        self.assertIsNone(report.plan)
        self.assertTrue(report.reasons)

    def test_budget_overrun_is_deferred_and_keeps_plan_for_review(self):
        report = self.engine.decide(
            "عدّل الملف ثم اكتب النتيجة",
            budget=ResourceBudget(max_seconds=1),
        )

        self.assertEqual(report.status, DecisionStatus.DEFERRED_RESOURCE)
        self.assertIsNotNone(report.plan)
        self.assertIsNotNone(report.estimate)
        self.assertIn("max_seconds", report.estimate.exceeded_limits)

    def test_report_is_json_compatible(self):
        report = self.engine.decide("خطط لقراءة الملف")
        data = report.to_dict()

        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["plan"]["goal"]["goal_id"], report.plan.goal.goal_id)
        self.assertIsInstance(data["estimate"]["steps"], list)

    def test_reasoning_rule_can_block_planning_with_a_trace(self):
        report = self.engine.decide(
            "اقرأ الملف /tmp/input.txt",
            facts=[Fact("risk", "high", source="policy")],
            rules=[
                Rule(
                    "block_high_risk",
                    (("risk", "high"),),
                    Fact("decision", "blocked", source="rule:block_high_risk"),
                )
            ],
        )

        self.assertEqual(report.status, DecisionStatus.NEEDS_CLARIFICATION)
        self.assertIsNone(report.plan)
        self.assertTrue(report.reasoning.has("decision", "blocked"))
        self.assertEqual(
            report.reasoning.explain("decision", "blocked")[0].rule_id,
            "block_high_risk",
        )


if __name__ == "__main__":
    unittest.main()
