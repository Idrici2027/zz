"""Bounded failure classification and replanning for AGENT Z.

This module never retries forever and never hides uncertainty. It can request a
bounded retry for transient failures or replace one failed step with an explicit
caller-provided fallback while preserving dependency edges.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

from .planning import Goal, Plan, PlanStep, Planner, PlanningError


class ReplanningError(ValueError):
    """Raised when a failure or fallback violates the plan contract."""


class FailureClass(StrEnum):
    TRANSIENT = "transient"
    APPROVAL_REQUIRED = "approval_required"
    PERMANENT = "permanent"
    UNKNOWN = "unknown"


class RecoveryAction(StrEnum):
    RETRY = "retry"
    REPLACE_STEP = "replace_step"
    WAITING_APPROVAL = "waiting_approval"
    STOP = "stop"


@dataclass(frozen=True)
class FallbackStep:
    action: str
    requires_approval: bool = False


@dataclass(frozen=True)
class RecoveryDecision:
    action: RecoveryAction
    failure_class: FailureClass
    failed_step_id: str
    attempt: int
    reason: str
    plan: Plan | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["action"] = self.action.value
        data["failure_class"] = self.failure_class.value
        if self.plan:
            data["plan"] = {
                "goal_id": self.plan.goal_id,
                "steps": [asdict(step) for step in self.plan.steps],
            }
        return data


class ReplanningEngine:
    """Choose one bounded recovery action and preserve plan dependencies."""

    _TRANSIENT_WORDS = ("timeout", "timed out", "temporary", "busy", "مهلة", "مؤقت", "مشغول")
    _APPROVAL_WORDS = (
        "approval",
        "permission",
        "consent",
        "موافقة",
        "إذن",
        "صلاحية",
    )
    _PERMANENT_WORDS = (
        "invalid",
        "not found",
        "unsupported",
        "غير صالح",
        "غير موجود",
        "غير مدعوم",
    )

    def __init__(self, *, max_retries: int = 2) -> None:
        if max_retries < 0:
            raise ReplanningError("max_retries must not be negative")
        self.max_retries = max_retries
        self._planner = Planner()

    def replan(
        self,
        plan: Plan,
        *,
        failed_step_id: str,
        reason: str,
        attempt: int = 0,
        fallback: FallbackStep | None = None,
    ) -> RecoveryDecision:
        """Return a bounded retry, replacement, approval wait, or safe stop."""

        if failed_step_id not in plan.step_ids():
            raise ReplanningError(f"unknown failed step: {failed_step_id}")
        if attempt < 0:
            raise ReplanningError("attempt must not be negative")
        normalized_reason = reason.strip()
        if not normalized_reason:
            raise ReplanningError("failure reason must not be empty")
        failure_class = self.classify(normalized_reason)
        next_attempt = attempt + 1

        if failure_class is FailureClass.APPROVAL_REQUIRED:
            return RecoveryDecision(
                RecoveryAction.WAITING_APPROVAL,
                failure_class,
                failed_step_id,
                attempt,
                "user approval is required before continuing",
            )
        if failure_class is FailureClass.TRANSIENT and attempt < self.max_retries:
            return RecoveryDecision(
                RecoveryAction.RETRY,
                failure_class,
                failed_step_id,
                next_attempt,
                f"bounded retry {next_attempt}/{self.max_retries}",
                plan,
            )
        if fallback and attempt < self.max_retries:
            replacement = self._replace_step(plan, failed_step_id, fallback, next_attempt)
            return RecoveryDecision(
                RecoveryAction.REPLACE_STEP,
                failure_class,
                failed_step_id,
                next_attempt,
                "explicit fallback substituted while preserving dependencies",
                replacement,
            )
        return RecoveryDecision(
            RecoveryAction.STOP,
            failure_class,
            failed_step_id,
            attempt,
            "no safe bounded recovery is available",
        )

    def classify(self, reason: str) -> FailureClass:
        lowered = reason.casefold()
        if any(word in lowered for word in self._APPROVAL_WORDS):
            return FailureClass.APPROVAL_REQUIRED
        if any(word in lowered for word in self._TRANSIENT_WORDS):
            return FailureClass.TRANSIENT
        if any(word in lowered for word in self._PERMANENT_WORDS):
            return FailureClass.PERMANENT
        return FailureClass.UNKNOWN

    def _replace_step(
        self,
        plan: Plan,
        failed_step_id: str,
        fallback: FallbackStep,
        attempt: int,
    ) -> Plan:
        if not fallback.action.strip():
            raise ReplanningError("fallback action must not be empty")
        replacement_id = f"{failed_step_id}-fallback-{attempt}"
        failed = next(step for step in plan.steps if step.step_id == failed_step_id)
        replacement = PlanStep.create(
            replacement_id,
            fallback.action,
            prerequisites=failed.prerequisites,
            requires_approval=fallback.requires_approval,
        )
        candidates: list[PlanStep] = []
        for step in plan.steps:
            if step.step_id == failed_step_id:
                candidates.append(replacement)
                continue
            prerequisites = tuple(
                replacement_id if dependency == failed_step_id else dependency
                for dependency in step.prerequisites
            )
            candidates.append(
                PlanStep.create(
                    step.step_id,
                    step.action,
                    prerequisites=prerequisites,
                    requires_approval=step.requires_approval,
                )
            )
        goal = Goal.from_text(
            "replanned execution",
            ("the replanned steps complete",),
            goal_id=plan.goal_id,
        )
        try:
            return self._planner.build(goal, candidates)
        except PlanningError as error:
            raise ReplanningError(str(error)) from error
