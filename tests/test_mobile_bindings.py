"""Tests for plan-driven Android tool binding."""

import tempfile
import unittest
from pathlib import Path

from agentz.decision import DecisionEngine
from agentz.decomposition import GoalDecomposer
from agentz.execution import ExecutionEngine
from agentz.executor import default_registry_and_executor
from agentz.mobile_bindings import bind_local_plan
from agentz.orchestration import RequestExecutor, ToolBinding
from agentz.runtime import ToolObservation
from agentz.verification import VerificationStatus


class MobileBindingTests(unittest.TestCase):
    def test_multistep_create_review_and_verify_gets_complete_bindings(self):
        plan = GoalDecomposer().decompose_text("اكتب ملف result.txt ثم راجعه").plan

        bindings = bind_local_plan(
            plan,
            ToolBinding(
                "write_artifact",
                {"path": "result.txt", "content": "test content"},
            ),
        )

        self.assertEqual(set(bindings), set(plan.step_ids()))
        self.assertEqual(bindings[plan.steps[0].step_id].tool_name, "write_artifact")
        self.assertEqual(bindings[plan.steps[1].step_id].tool_name, "read_artifact")
        self.assertEqual(
            bindings[plan.steps[1].step_id].arguments,
            {"path": "result.txt"},
        )
        self.assertEqual(bindings[plan.steps[-1].step_id].tool_name, "list_workspace")

    def test_single_step_request_still_binds_final_verification(self):
        plan = GoalDecomposer().decompose_text("اكتب ملف result.txt").plan
        bindings = bind_local_plan(
            plan,
            ToolBinding("write_artifact", {"path": "result.txt", "content": "x"}),
        )

        self.assertEqual(set(bindings), set(plan.step_ids()))
        self.assertEqual(bindings[plan.steps[-1].step_id].tool_name, "list_workspace")

    def test_unsupported_external_action_invalidates_the_whole_binding(self):
        plan = GoalDecomposer().decompose_text("اكتب ملف result.txt ثم أرسلها").plan

        bindings = bind_local_plan(
            plan,
            ToolBinding(
                "write_artifact",
                {"path": "result.txt", "content": "test content"},
            ),
        )

        self.assertEqual(bindings, {})

    def test_first_tool_must_match_the_first_planned_action(self):
        plan = GoalDecomposer().decompose_text("اقرأ notes.txt ثم اكتب ملف result.txt").plan

        bindings = bind_local_plan(
            plan,
            ToolBinding(
                "write_artifact",
                {"path": "result.txt", "content": "test content"},
            ),
        )

        self.assertEqual(bindings, {})

    def test_workspace_listing_action_maps_to_workspace_listing_tool(self):
        plan = GoalDecomposer().decompose_text("list files").plan

        bindings = bind_local_plan(plan, ToolBinding("list_workspace", {}))

        self.assertEqual(set(bindings), set(plan.step_ids()))
        self.assertTrue(all(call.tool_name == "list_workspace" for call in bindings.values()))

    def test_web_read_plan_reuses_the_requested_url_for_final_verification(self):
        url = "https://platform.example.org/article"
        plan = GoalDecomposer().decompose_text(f"افتح {url}").plan

        bindings = bind_local_plan(plan, ToolBinding("read_url", {"url": url}))

        self.assertEqual(set(bindings), set(plan.step_ids()))
        self.assertTrue(all(call.tool_name == "read_url" for call in bindings.values()))
        self.assertTrue(all(call.arguments == {"url": url} for call in bindings.values()))

    def test_public_web_request_runs_through_registered_url_contract(self):
        text = "افتح https://platform.example.org/article"
        with tempfile.TemporaryDirectory() as directory:
            registry, executor = default_registry_and_executor(Path(directory) / "workspace")
            calls = []

            def fake_read_url(arguments):
                calls.append(arguments["url"])
                return ToolObservation(
                    True,
                    "read public page",
                    {"url": arguments["url"], "body": "page content"},
                    (arguments["url"],),
                )

            executor.handlers["read_url"] = fake_read_url
            plan = DecisionEngine().decide(text).plan.plan
            bindings = bind_local_plan(
                plan,
                ToolBinding("read_url", {"url": "https://platform.example.org/article"}),
            )
            request_executor = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=executor,
            )
            denied = request_executor.run(text, bindings=bindings)
            calls_after_denial = list(calls)
            report = request_executor.run(text, bindings=bindings, allow_network=True)

        self.assertEqual(denied.status, "failed")
        self.assertEqual(calls_after_denial, [])
        self.assertEqual(report.status, "succeeded")
        self.assertEqual(report.verification.status, VerificationStatus.VERIFIED)
        self.assertEqual(calls, ["https://platform.example.org/article"] * len(plan.steps))

    def test_phone_binding_completes_write_review_verify_cycle(self):
        text = "اكتب ملف result.txt ثم راجعه"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry, executor = default_registry_and_executor(root / "workspace")
            plan = DecisionEngine().decide(text).plan.plan
            bindings = bind_local_plan(
                plan,
                ToolBinding(
                    "write_artifact",
                    {"path": "result.txt", "content": "test content"},
                ),
            )
            report = RequestExecutor(
                decision=DecisionEngine(),
                execution=ExecutionEngine(),
                registry=registry,
                tool_executor=executor,
            ).run(text, bindings=bindings)

            self.assertEqual(report.status, "succeeded")
            self.assertEqual(report.execution.status.value, "succeeded")
            self.assertEqual(report.verification.status, VerificationStatus.VERIFIED)
            self.assertEqual(
                (root / "workspace" / "result.txt").read_text(encoding="utf-8"),
                "test content",
            )


if __name__ == "__main__":
    unittest.main()
