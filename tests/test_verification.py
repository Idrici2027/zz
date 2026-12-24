import unittest
from types import SimpleNamespace

from agentz.execution import ExecutionReport, StepExecution, StepStatus
from agentz.planning import Goal, Plan, PlanStep
from agentz.tools import (
    ToolRisk,
    ToolSpec,
    ToolVerificationContract,
    VerificationContractKind,
)
from agentz.verification import ResultVerifier, VerificationStatus


class ResultVerifierTests(unittest.TestCase):
    def setUp(self):
        self.goal = Goal.from_text("write result", ("result is observable",), goal_id="verify")
        self.plan = Plan(
            "verify",
            (
                PlanStep.create("step-001", "Write result"),
                PlanStep.create("step-002", "Verify result", prerequisites=("step-001",)),
            ),
        )

    def test_verified_requires_successful_final_verification_evidence(self):
        execution = ExecutionReport(
            "verify",
            StepStatus.SUCCEEDED,
            (
                StepExecution("step-001", StepStatus.SUCCEEDED, "wrote", ("result.txt",)),
                StepExecution("step-002", StepStatus.SUCCEEDED, "verified", ("result.txt",)),
            ),
            (),
        )
        report = ResultVerifier().verify(self.plan, self.goal.success_conditions, execution)
        self.assertEqual(report.status, VerificationStatus.VERIFIED)
        self.assertIn("result.txt", report.evidence)

    def test_success_without_final_verification_is_unverified(self):
        plan = Plan("verify", (PlanStep.create("step-001", "Write result"),))
        execution = ExecutionReport(
            "verify",
            StepStatus.SUCCEEDED,
            (StepExecution("step-001", StepStatus.SUCCEEDED, "wrote", ("result.txt",)),),
            (),
        )
        report = ResultVerifier().verify(plan, self.goal.success_conditions, execution)
        self.assertEqual(report.status, VerificationStatus.UNVERIFIED)
        self.assertIn("explicit final verification", " ".join(report.reasons))

    def test_failed_execution_is_failed_not_unverified(self):
        execution = ExecutionReport(
            "verify",
            StepStatus.FAILED,
            (StepExecution("step-001", StepStatus.FAILED, "write failed"),),
            (),
        )
        report = ResultVerifier().verify(self.plan, self.goal.success_conditions, execution)
        self.assertEqual(report.status, VerificationStatus.FAILED)

    def test_write_contract_requires_requested_path_in_evidence(self):
        execution = ExecutionReport(
            "verify",
            StepStatus.SUCCEEDED,
            (
                StepExecution("step-001", StepStatus.SUCCEEDED, "wrote", ("other.txt",)),
                StepExecution("step-002", StepStatus.SUCCEEDED, "verified", ("other.txt",)),
            ),
            (),
        )
        bindings = {
            "step-001": SimpleNamespace(
                tool_name="write_artifact", arguments={"path": "result.txt"}
            ),
            "step-002": SimpleNamespace(tool_name="list_workspace", arguments={}),
        }
        tool_specs = {
            "step-001": ToolSpec.create(
                "write_artifact",
                "1.0",
                "write",
                required_arguments=("path",),
                allowed_arguments=("path",),
                risk=ToolRisk.LOCAL_WRITE,
                verification_contract=ToolVerificationContract.create(
                    "artifact-path", "1.0", VerificationContractKind.ARTIFACT_PATH
                ),
            ),
            "step-002": ToolSpec.create(
                "list_workspace",
                "1.0",
                "list",
                verification_contract=ToolVerificationContract.create(
                    "workspace-listing", "1.0", VerificationContractKind.WORKSPACE_LISTING
                ),
            ),
        }
        report = ResultVerifier().verify(
            self.plan,
            self.goal.success_conditions,
            execution,
            bindings=bindings,
            tool_specs=tool_specs,
        )
        self.assertEqual(report.status, VerificationStatus.UNVERIFIED)
        self.assertIn("requested path", " ".join(report.reasons))


if __name__ == "__main__":
    unittest.main()
