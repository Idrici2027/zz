"""Deterministic resource estimation for AGENT Z plans.

Estimates are planning signals, not measurements. They are intentionally labeled
with uncertainty and never authorize execution. Device-specific calibration will
replace these conservative heuristics after measurements exist on the target phone.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

from .planning import Plan, PlanStep


class ResourceEstimationError(ValueError):
    """Raised when a budget or estimation input is invalid."""


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class ResourceBudget:
    """Optional limits used to accept, defer, or split a plan before execution."""

    max_seconds: int | None = None
    max_memory_mb: int | None = None
    max_risk_score: int | None = None

    def __post_init__(self) -> None:
        for name in ("max_seconds", "max_memory_mb", "max_risk_score"):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ResourceEstimationError(f"{name} must not be negative")


@dataclass(frozen=True)
class StepEstimate:
    step_id: str
    estimated_seconds: int
    estimated_memory_mb: int
    risk: RiskLevel
    risk_score: int
    uncertainty: float
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["risk"] = self.risk.value
        return data


@dataclass(frozen=True)
class PlanEstimate:
    plan_id: str
    steps: tuple[StepEstimate, ...]
    total_estimated_seconds: int
    peak_estimated_memory_mb: int
    total_risk_score: int
    accepted: bool
    exceeded_limits: tuple[str, ...]
    options: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "steps": [step.to_dict() for step in self.steps],
            "total_estimated_seconds": self.total_estimated_seconds,
            "peak_estimated_memory_mb": self.peak_estimated_memory_mb,
            "total_risk_score": self.total_risk_score,
            "accepted": self.accepted,
            "exceeded_limits": list(self.exceeded_limits),
            "options": list(self.options),
            "warnings": list(self.warnings),
        }


class ResourceEstimator:
    """Estimate sequential plan cost without accessing the network or device."""

    _HIGH_RISK_WORDS = (
        "delete",
        "احذف",
        "pay",
        "ادفع",
        "publish",
        "انشر",
        "install",
        "ثبّت",
        "ثبيت",
    )
    _MEDIUM_RISK_WORDS = (
        "send",
        "أرسل",
        "upload",
        "ارفع",
        "write",
        "اكتب",
        "modify",
        "عدّل",
        "عدل",
    )

    def estimate(self, plan: Plan, budget: ResourceBudget | None = None) -> PlanEstimate:
        """Estimate each step and compare totals with an optional budget."""

        if not plan.steps:
            raise ResourceEstimationError("cannot estimate an empty plan")
        estimates = tuple(self._estimate_step(step) for step in plan.steps)
        total_seconds = sum(item.estimated_seconds for item in estimates)
        peak_memory = max(item.estimated_memory_mb for item in estimates)
        total_risk = sum(item.risk_score for item in estimates)
        exceeded: list[str] = []
        if budget:
            if budget.max_seconds is not None and total_seconds > budget.max_seconds:
                exceeded.append("max_seconds")
            if budget.max_memory_mb is not None and peak_memory > budget.max_memory_mb:
                exceeded.append("max_memory_mb")
            if budget.max_risk_score is not None and total_risk > budget.max_risk_score:
                exceeded.append("max_risk_score")
        accepted = not exceeded
        options = (
            ("execute_sequentially", "checkpoint_after_each_step")
            if accepted
            else ("split_plan", "defer_high_risk_steps", "request_user_approval")
        )
        warnings = (
            "estimates are heuristic and must be calibrated on the target phone",
            "peak memory assumes sequential execution, not parallel execution",
        )
        if any(item.uncertainty >= 0.5 for item in estimates):
            warnings += ("one or more steps have high uncertainty",)
        return PlanEstimate(
            plan_id=plan.goal_id,
            steps=estimates,
            total_estimated_seconds=total_seconds,
            peak_estimated_memory_mb=peak_memory,
            total_risk_score=total_risk,
            accepted=accepted,
            exceeded_limits=tuple(exceeded),
            options=options,
            warnings=warnings,
        )

    def _estimate_step(self, step: PlanStep) -> StepEstimate:
        action = step.action.casefold()
        risk, risk_score = self._risk_for(action, step.requires_approval)
        base_seconds = max(5, 5 + len(step.action) // 8)
        base_memory = max(16, 16 + len(step.action) // 20)
        if risk is RiskLevel.MEDIUM:
            base_seconds += 10
            base_memory += 8
        elif risk is RiskLevel.HIGH:
            base_seconds += 20
            base_memory += 16
        uncertainty = 0.55 if risk is RiskLevel.HIGH else 0.35
        rationale = "length-based local heuristic"
        if step.requires_approval:
            rationale += "; explicit approval gate"
        return StepEstimate(
            step.step_id,
            base_seconds,
            base_memory,
            risk,
            risk_score,
            uncertainty,
            rationale,
        )

    def _risk_for(self, action: str, approval_required: bool) -> tuple[RiskLevel, int]:
        if approval_required or any(word in action for word in self._HIGH_RISK_WORDS):
            return RiskLevel.HIGH, 3
        if any(word in action for word in self._MEDIUM_RISK_WORDS):
            return RiskLevel.MEDIUM, 2
        return RiskLevel.LOW, 1
