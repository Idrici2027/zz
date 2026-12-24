"""Acceptance tests for the local goal-understanding milestone."""

import unittest

from agentz.goal_understanding import GoalIntent, GoalUnderstandingEngine, GoalUnderstandingError


class GoalUnderstandingTests(unittest.TestCase):
    def setUp(self):
        self.engine = GoalUnderstandingEngine()

    def test_arabic_create_goal_extracts_condition_and_language(self):
        understood = self.engine.understand("أنشئ تقريرًا عربيًا بحيث يحتوي على ثلاثة أقسام")
        self.assertEqual(understood.language, "ar")
        self.assertEqual(understood.intent, GoalIntent.CREATE)
        self.assertEqual(understood.success_conditions, ("يحتوي على ثلاثة أقسام",))
        self.assertGreaterEqual(understood.confidence, 0.8)

    def test_english_read_goal_is_supported(self):
        understood = self.engine.understand("Please read /tmp/notes.md without changing it")
        self.assertEqual(understood.language, "en")
        self.assertEqual(understood.intent, GoalIntent.READ)
        self.assertIn("/tmp/notes.md", understood.entities["paths"])
        self.assertTrue(understood.constraints)

    def test_mixed_text_is_marked_mixed(self):
        understood = self.engine.understand("ابحث عن ملف README.md في project-1")
        self.assertEqual(understood.language, "mixed")
        self.assertEqual(understood.intent, GoalIntent.SEARCH)

    def test_url_and_quoted_entities_are_auditable(self):
        understood = self.engine.understand('اقرأ "https://example.com" واشرح المحتوى')
        self.assertEqual(understood.entities["urls"], ("https://example.com",))
        self.assertEqual(understood.entities["quoted"], ("https://example.com",))

    def test_unknown_intent_is_conservative(self):
        understood = self.engine.understand("موضوع عام بلا فعل واضح")
        self.assertEqual(understood.intent, GoalIntent.UNKNOWN)
        self.assertTrue(understood.warnings)
        self.assertLess(understood.confidence, 0.8)

    def test_goal_contract_is_compatible_with_planner(self):
        goal = self.engine.understand_as_goal(
            "أنشئ ملف خطة بحيث يكون الملف موجودًا", goal_id="goal-1"
        )
        self.assertEqual(goal.goal_id, "goal-1")
        self.assertEqual(goal.success_conditions, ("يكون الملف موجودًا",))

    def test_empty_and_oversized_inputs_are_rejected(self):
        with self.assertRaises(GoalUnderstandingError):
            self.engine.understand("   ")
        with self.assertRaises(GoalUnderstandingError):
            self.engine.understand("x" * (self.engine.MAX_INPUT_LENGTH + 1))


if __name__ == "__main__":
    unittest.main()
