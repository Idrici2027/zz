"""Acceptance tests for explicit local goals and plans."""

import unittest

from agentz.planning import Goal, PlanStep, Planner, PlanningError


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.goal = Goal.from_text(
            "Prepare a local report",
            ["report file exists", "report contains the requested sections"],
            goal_id="goal-1",
        )

    def test_goal_requires_explicit_success_conditions(self):
        self.assertEqual(self.goal.description, "Prepare a local report")
        self.assertEqual(len(self.goal.success_conditions), 2)
        with self.assertRaises(PlanningError):
            Goal.from_text("goal", [])
        with self.assertRaises(PlanningError):
            Goal.from_text("  ", ["done"])

    def test_planner_returns_stable_topological_order(self):
        steps = [
            PlanStep.create("write", "Write report", prerequisites=["collect"]),
            PlanStep.create("collect", "Collect local facts"),
            PlanStep.create("review", "Review report", prerequisites=["write"]),
        ]
        plan = Planner().build(self.goal, steps)
        self.assertEqual(plan.step_ids(), ("collect", "write", "review"))
        self.assertEqual(plan.next_ready_steps(), (steps[1],))
        self.assertEqual(plan.next_ready_steps(["collect"]), (steps[0],))
        self.assertEqual(plan.next_ready_steps(["collect", "write"]), (steps[2],))

    def test_plan_rejects_unknown_dependency_and_cycle(self):
        with self.assertRaisesRegex(PlanningError, "unknown prerequisite"):
            Planner().build(
                self.goal,
                [PlanStep.create("write", "Write", prerequisites=["missing"])],
            )
        with self.assertRaisesRegex(PlanningError, "dependency cycle"):
            Planner().build(
                self.goal,
                [
                    PlanStep.create("a", "A", prerequisites=["b"]),
                    PlanStep.create("b", "B", prerequisites=["a"]),
                ],
            )

    def test_plan_rejects_duplicates_and_invalid_steps(self):
        with self.assertRaises(PlanningError):
            Planner().build(
                self.goal,
                [PlanStep.create("same", "A"), PlanStep.create("same", "B")],
            )
        with self.assertRaises(PlanningError):
            PlanStep.create("a", "A", prerequisites=["a"])
        with self.assertRaises(PlanningError):
            PlanStep.create("a", " ")

    def test_approval_requirement_is_preserved_without_execution(self):
        step = PlanStep.create("send", "Send external message", requires_approval=True)
        plan = Planner().build(self.goal, [step])
        self.assertTrue(plan.steps[0].requires_approval)

    def test_completed_step_validation_is_strict(self):
        plan = Planner().build(self.goal, [PlanStep.create("collect", "Collect")])
        with self.assertRaisesRegex(PlanningError, "not in plan"):
            plan.next_ready_steps(["unknown"])


if __name__ == "__main__":
    unittest.main()
