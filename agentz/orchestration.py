"""Full local request cycle for AGENT Z.

This module deliberately requires explicit step-to-tool bindings. Natural
language never becomes a tool name or executable code by itself.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any, Mapping
from typing import Iterable

from .audit import AuditEvent, AuditLog
from .checkpoint_store import ExecutionCheckpoint, ExecutionCheckpointStore
from .decision import DecisionEngine, DecisionReport, DecisionStatus
from .execution import (
    ApprovalGate,
    CancellationToken,
    ExecutionEngine,
    ExecutionReport,
    StepObservation,
    StepStatus,
)
from .planning import PlanStep
from .resource_estimation import ResourceBudget
from .reasoning import Fact, Rule
from .replanning import RecoveryDecision, ReplanningEngine
from .runtime import ToolObservation
from .tools import ToolError, ToolIdempotency, ToolRegistry, ToolRetryPolicy
from .verification import ResultVerifier, VerificationReport, VerificationStatus


@dataclass(frozen=True)
class ToolBinding:
    """Explicit binding from one planned step to one registered tool call."""

    tool_name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class RequestExecutionReport:
    """Combined decision and execution evidence for one user request."""

    decision: DecisionReport
    execution: ExecutionReport | None
    verification: VerificationReport | None = None
    recovery: RecoveryDecision | None = None
    replayed: bool = False
    replay_status: str | None = None

    @property
    def status(self) -> str:
        if self.replay_status is not None:
            return self.replay_status
        if (
            self.verification is not None
            and self.verification.status is not VerificationStatus.VERIFIED
        ):
            return self.verification.status.value
        if self.execution is not None:
            return self.execution.status.value
        return self.decision.status.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "decision": self.decision.to_dict(),
            "execution": self.execution.to_dict() if self.execution else None,
            "verification": self.verification.to_dict() if self.verification else None,
            "recovery": self.recovery.to_dict() if self.recovery else None,
            "replayed": self.replayed,
        }


class RequestExecutor:
    """Connect decision, registry validation, bounded execution, and adapters."""

    def __init__(
        self,
        *,
        decision: DecisionEngine,
        execution: ExecutionEngine,
        registry: ToolRegistry,
        tool_executor: Any,
        checkpoint_store: ExecutionCheckpointStore | None = None,
        audit_log: AuditLog | None = None,
        verifier: ResultVerifier | None = None,
        replanner: ReplanningEngine | None = None,
    ) -> None:
        self.decision = decision
        self.execution = execution
        self.registry = registry
        self.tool_executor = tool_executor
        self.checkpoint_store = checkpoint_store
        self.audit_log = audit_log
        self.verifier = verifier or ResultVerifier()
        self.replanner = replanner or ReplanningEngine()

    def run(
        self,
        text: str,
        *,
        bindings: Mapping[str, ToolBinding],
        budget: ResourceBudget | None = None,
        approval: ApprovalGate | None = None,
        cancellation: CancellationToken | None = None,
        request_id: str = "request",
        resume: bool = False,
        facts: Iterable[Fact] = (),
        rules: Iterable[Rule] = (),
        allow_network: bool = False,
    ) -> RequestExecutionReport:
        """Run a request only when it produces a safe, accepted decision."""

        if not isinstance(allow_network, bool):
            raise ValueError("allow_network must be a boolean")
        checkpoint = None
        fingerprint = self._fingerprint(text, bindings, allow_network=allow_network)
        if self.checkpoint_store is not None:
            try:
                existing = self.checkpoint_store.load()
            except Exception:
                existing = None
            if existing is not None and existing.request_id == request_id:
                if existing.status in {"succeeded", "failed", "cancelled"} and not resume:
                    if (
                        existing.request_fingerprint is not None
                        and existing.request_fingerprint != fingerprint
                    ):
                        raise ValueError(
                            "request_id was already used for different request content"
                        )
                    decision = self.decision.decide(
                        text,
                        goal_id=existing.plan_id,
                        budget=budget,
                        facts=facts,
                        rules=rules,
                    )
                    return RequestExecutionReport(
                        decision,
                        None,
                        None,
                        None,
                        replayed=True,
                        replay_status=existing.status,
                    )
        if resume and self.checkpoint_store is not None:
            checkpoint = self.checkpoint_store.load()
            if checkpoint.request_id != request_id:
                raise ValueError("checkpoint request_id does not match request")
            decision = self.decision.decide(
                text,
                goal_id=checkpoint.plan_id,
                budget=budget,
                facts=facts,
                rules=rules,
            )
        else:
            decision = self.decision.decide(
                text,
                budget=budget,
                facts=facts,
                rules=rules,
            )
        if resume and checkpoint is not None and checkpoint.active_step is not None:
            binding = bindings.get(checkpoint.active_step)
            if binding is None:
                raise ValueError(
                    f"checkpoint active step has no tool binding: {checkpoint.active_step}"
                )
            spec = self.registry.get(binding.tool_name)
            if spec.idempotency is not ToolIdempotency.IDEMPOTENT:
                return RequestExecutionReport(
                    decision, None, None, None, replayed=True, replay_status="unknown"
                )
        if decision.status is not DecisionStatus.READY or decision.plan is None:
            return RequestExecutionReport(decision, None)

        approved_steps: set[str] = set()
        attempts_so_far: dict[str, int] = dict(checkpoint.attempts) if checkpoint else {}

        def approval_gate(step: PlanStep) -> bool:
            approved = approval(step) if approval else False
            if approved:
                approved_steps.add(step.step_id)
            return approved

        def runner(step: PlanStep, token: CancellationToken) -> StepObservation:
            binding = bindings.get(step.step_id)
            if binding is None:
                return StepObservation(False, f"no tool binding for {step.step_id}")
            try:
                spec = self.registry.get(binding.tool_name)
                if spec.verification_contract is None:
                    return StepObservation(False, f"tool has no verification contract: {spec.name}")
                call = self.registry.validate_call(
                    binding.tool_name,
                    binding.arguments,
                    approved=step.step_id in approved_steps,
                    allow_network=allow_network,
                )
            except (ToolError, ValueError) as error:
                return StepObservation(False, f"tool validation/execution error: {error}")

            while True:
                try:
                    token.raise_if_cancelled()
                    if self.checkpoint_store is not None:
                        self.checkpoint_store.save(
                            ExecutionCheckpoint(
                                request_id,
                                decision.plan.plan.goal_id,
                                tuple(completed_so_far),
                                status="in_flight",
                                attempts=tuple(sorted(attempts_so_far.items())),
                                request_fingerprint=fingerprint,
                                active_step=step.step_id,
                            )
                        )
                    if self.audit_log is not None:
                        self.audit_log.append(
                            AuditEvent(
                                request_id,
                                "tool_started",
                                {
                                    "step_id": step.step_id,
                                    "tool": binding.tool_name,
                                    "arguments": binding.arguments,
                                    "attempt": attempts_so_far.get(step.step_id, 0),
                                },
                            )
                        )
                    if call.network_access:
                        observation = self.tool_executor.execute(call, allow_network=allow_network)
                    else:
                        observation = self.tool_executor.execute(call)
                    token.raise_if_cancelled()
                    result = self._to_step_observation(observation)
                except Exception as error:
                    result = StepObservation(False, f"tool adapter error: {error}")
                if not result.ok and self.audit_log is not None:
                    self.audit_log.append(
                        AuditEvent(
                            request_id,
                            "tool_failed",
                            {
                                "step_id": step.step_id,
                                "tool": binding.tool_name,
                                "error": result.summary,
                                "attempt": attempts_so_far.get(step.step_id, 0),
                            },
                        )
                    )
                if (
                    result.ok
                    or spec.retry_policy is not ToolRetryPolicy.SAFE
                    or self.replanner.classify(result.summary).value != "transient"
                    or attempts_so_far.get(step.step_id, 0) >= self.replanner.max_retries
                ):
                    break
                attempts_so_far[step.step_id] = attempts_so_far.get(step.step_id, 0) + 1
                if self.checkpoint_store is not None:
                    self.checkpoint_store.save(
                        ExecutionCheckpoint(
                            request_id,
                            decision.plan.plan.goal_id,
                            tuple(completed_so_far),
                            status="retrying",
                            attempts=tuple(sorted(attempts_so_far.items())),
                            request_fingerprint=fingerprint,
                            active_step=step.step_id,
                        )
                    )

            if self.audit_log is not None:
                self.audit_log.append(
                    AuditEvent(
                        request_id,
                        "tool_finished",
                        {
                            "step_id": step.step_id,
                            "tool": binding.tool_name,
                            "ok": result.ok,
                            "summary": result.summary,
                            "evidence": result.evidence,
                            "attempt": attempts_so_far.get(step.step_id, 0),
                        },
                    )
                )
            return result

        completed_steps = checkpoint.completed_steps if checkpoint else ()
        completed_so_far = set(completed_steps)

        def checkpoint_step(step_result: Any) -> None:
            if self.checkpoint_store is None or step_result.status.value != "succeeded":
                return
            completed_so_far.add(step_result.step_id)
            completed = tuple(
                step.step_id
                for step in decision.plan.plan.steps
                if step.step_id in completed_so_far
            )
            self.checkpoint_store.save(
                ExecutionCheckpoint(
                    request_id,
                    decision.plan.plan.goal_id,
                    completed,
                    attempts=tuple(sorted(attempts_so_far.items())),
                    request_fingerprint=fingerprint,
                    active_step=None,
                )
            )

        execution = self.execution.execute(
            decision.plan.plan,
            runner,
            approval=approval_gate,
            cancellation=cancellation,
            require_evidence=True,
            completed_steps=completed_steps,
            on_step_complete=checkpoint_step,
            total_timeout_seconds=budget.max_seconds if budget is not None else None,
        )
        if self.checkpoint_store is not None:
            completed = tuple(
                step.step_id for step in execution.steps if step.status.value == "succeeded"
            )
            self.checkpoint_store.save(
                ExecutionCheckpoint(
                    request_id,
                    decision.plan.plan.goal_id,
                    completed,
                    status=execution.status.value,
                    attempts=tuple(sorted(attempts_so_far.items())),
                    request_fingerprint=fingerprint,
                    active_step=None,
                )
            )
        verification = None
        if execution.status in {StepStatus.SUCCEEDED, StepStatus.FAILED}:
            tool_specs = {
                step_id: self.registry.get(binding.tool_name)
                for step_id, binding in bindings.items()
                if binding.tool_name in self.registry.names()
            }
            verification = self.verifier.verify(
                decision.plan.plan,
                decision.understood.success_conditions,
                execution,
                bindings=bindings,
                tool_specs=tool_specs,
            )
        recovery = None
        if verification is not None and verification.status is not VerificationStatus.VERIFIED:
            failed = next(
                (step for step in execution.steps if step.status is StepStatus.FAILED),
                execution.steps[-1] if execution.steps else None,
            )
            if failed is not None:
                recovery = self.replanner.replan(
                    decision.plan.plan,
                    failed_step_id=failed.step_id,
                    reason="; ".join(verification.reasons),
                )
        return RequestExecutionReport(decision, execution, verification, recovery)

    @staticmethod
    def _fingerprint(
        text: str, bindings: Mapping[str, ToolBinding], *, allow_network: bool = False
    ) -> str:
        payload = {
            "text": text,
            "allow_network": allow_network,
            "bindings": {
                step_id: {
                    "tool_name": binding.tool_name,
                    "arguments": binding.arguments,
                }
                for step_id, binding in sorted(bindings.items())
            },
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    @staticmethod
    def _to_step_observation(observation: ToolObservation) -> StepObservation:
        return StepObservation(
            observation.ok,
            observation.summary,
            observation.evidence,
            dict(observation.data),
        )


__all__ = ["RequestExecutionReport", "RequestExecutor", "ToolBinding"]
