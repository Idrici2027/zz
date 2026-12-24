"""Deterministic, tool-specific result verification for AGENT Z."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Iterable, Mapping

from .execution import ExecutionReport, StepStatus
from .planning import Plan
from .tools import ToolSpec, VerificationContractKind


class VerificationStatus(StrEnum):
    VERIFIED = "verified"
    FAILED = "failed"
    UNVERIFIED = "unverified"


@dataclass(frozen=True)
class VerificationReport:
    status: VerificationStatus
    conditions: tuple[str, ...]
    evidence: tuple[str, ...]
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "conditions": list(self.conditions),
            "evidence": list(self.evidence),
            "reasons": list(self.reasons),
        }


class ResultVerifier:
    """Verify observable contracts, including the contract of each tool."""

    def verify(
        self,
        plan: Plan,
        conditions: Iterable[str],
        execution: ExecutionReport,
        *,
        bindings: Mapping[str, Any] | None = None,
        tool_specs: Mapping[str, ToolSpec] | None = None,
    ) -> VerificationReport:
        expected = tuple(conditions)
        evidence = tuple(item for step in execution.steps for item in step.evidence if item)
        reasons: list[str] = []
        if execution.status is not StepStatus.SUCCEEDED:
            reasons.append(f"execution status is {execution.status.value}")
            return VerificationReport(VerificationStatus.FAILED, expected, evidence, tuple(reasons))
        if any(step.status is not StepStatus.SUCCEEDED for step in execution.steps):
            reasons.append("not every plan step succeeded")
            return VerificationReport(VerificationStatus.FAILED, expected, evidence, tuple(reasons))
        if not expected:
            reasons.append("no success condition was declared")
            return VerificationReport(
                VerificationStatus.UNVERIFIED, expected, evidence, tuple(reasons)
            )
        if not evidence:
            reasons.append("execution produced no observable evidence")
            return VerificationReport(
                VerificationStatus.UNVERIFIED, expected, evidence, tuple(reasons)
            )
        if not plan.steps or not plan.steps[-1].action.casefold().startswith("verify"):
            reasons.append("plan has no explicit final verification step")
            return VerificationReport(
                VerificationStatus.UNVERIFIED, expected, evidence, tuple(reasons)
            )
        if not execution.steps[-1].evidence:
            reasons.append("final verification step produced no evidence")
            return VerificationReport(
                VerificationStatus.UNVERIFIED, expected, evidence, tuple(reasons)
            )
        contract_error = self._check_tool_contracts(execution, bindings or {}, tool_specs or {})
        if contract_error:
            reasons.append(contract_error)
            return VerificationReport(
                VerificationStatus.UNVERIFIED, expected, evidence, tuple(reasons)
            )
        reasons.append("all steps and tool-specific evidence contracts are verified")
        return VerificationReport(VerificationStatus.VERIFIED, expected, evidence, tuple(reasons))

    @staticmethod
    def _check_tool_contracts(
        execution: ExecutionReport,
        bindings: Mapping[str, Any],
        tool_specs: Mapping[str, ToolSpec],
    ) -> str | None:
        if not bindings and not tool_specs:
            return None
        for step in execution.steps:
            if any(item.startswith("checkpoint:") for item in step.evidence):
                continue
            binding = bindings.get(step.step_id)
            spec = tool_specs.get(step.step_id)
            if binding is None or spec is None:
                return f"missing binding contract for {step.step_id}"
            arguments = getattr(binding, "arguments", {})
            evidence = set(step.evidence)
            contract = spec.verification_contract
            if contract is None:
                return f"no verification contract is registered for tool: {spec.name}"
            if contract.kind is VerificationContractKind.ARTIFACT_PATH:
                path = str(arguments.get("path", "")).strip()
                if not path or path not in evidence:
                    return f"{spec.name} evidence does not prove the requested path"
            elif contract.kind is VerificationContractKind.URL:
                url = str(arguments.get("url", "")).strip()
                if not url or url not in evidence:
                    return "read_url evidence does not prove the requested URL"
            elif contract.kind is VerificationContractKind.WORKSPACE_LISTING:
                if not step.summary.casefold().startswith("found "):
                    return "list_workspace summary is not a recognized listing result"
            else:
                return f"unsupported verification contract: {contract.kind}"
        return None


__all__ = ["ResultVerifier", "VerificationReport", "VerificationStatus"]
