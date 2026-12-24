import unittest

from agentz.reasoning import Fact, ReasoningError, Rule, RuleEngine


class RuleEngineTests(unittest.TestCase):
    def test_derives_fact_and_keeps_trace(self):
        report = RuleEngine().infer(
            [Fact("file_exists", "input.txt", source="observation")],
            [
                Rule(
                    "can_read",
                    (("file_exists", "input.txt"),),
                    Fact("readable", "input.txt", source="rule:can_read"),
                )
            ],
        )
        self.assertTrue(report.has("readable", "input.txt"))
        trace = report.explain("readable", "input.txt")
        self.assertEqual(trace[0].rule_id, "can_read")
        self.assertEqual(trace[0].supports, (("file_exists", "input.txt"),))

    def test_requires_all_premises(self):
        report = RuleEngine().infer(
            [Fact("a", "yes")],
            [Rule("join", (("a", "yes"), ("b", "yes")), Fact("c", "yes"))],
        )
        self.assertFalse(report.has("c", "yes"))
        self.assertEqual(report.derivations, ())

    def test_chains_are_bounded_and_deterministic(self):
        rules = [
            Rule("r1", (("n", "1"),), Fact("n", "2")),
            Rule("r2", (("n", "2"),), Fact("n", "3")),
            Rule("r3", (("n", "3"),), Fact("n", "4")),
        ]
        report = RuleEngine(max_rounds=2).infer([Fact("n", "1")], rules)
        self.assertTrue(report.has("n", "3"))
        self.assertFalse(report.has("n", "4"))
        self.assertTrue(report.stopped_by_bound)

    def test_duplicate_conclusions_do_not_overwrite_first_source(self):
        report = RuleEngine().infer(
            [Fact("ready", "yes", source="user")],
            [
                Rule("one", (("ready", "yes"),), Fact("go", "yes", source="one")),
                Rule("two", (("ready", "yes"),), Fact("go", "yes", source="two")),
            ],
        )
        self.assertEqual(report.facts[-1].source, "one")
        self.assertEqual(len(report.explain("go", "yes")), 1)

    def test_invalid_confidence_and_bounds_are_rejected(self):
        with self.assertRaises(ReasoningError):
            Fact("x", "y", confidence=2)
        with self.assertRaises(ValueError):
            RuleEngine(max_rounds=0)

    def test_initial_fact_bound_is_enforced(self):
        with self.assertRaises(ReasoningError):
            RuleEngine(max_facts=1).infer([Fact("a", "1"), Fact("b", "2")], [])


if __name__ == "__main__":
    unittest.main()
