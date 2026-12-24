"""Auditable local decision layer for AGENT Z.

The decision engine connects conservative goal understanding to planning and
resource estimation. It does not execute tools, call a network, or claim
semantic understanding beyond the declared parser contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Iterable

from .decomposition import DecomposedPlan, GoalDecomposer
from .goal_understanding import GoalIntent, GoalUnderstandingEngine, UnderstoodGoal
from .planning import PlanningError
from .resource_estimation import PlanEstimate, ResourceBudget, ResourceEstimator
from .reasoning import Fact, ReasoningReport, Rule, RuleEngine


class DecisionError(ValueError):
    """Raised when a decision cannot be produced safely."""


class DecisionStatus(StrEnum):
    READY = "ready"
    NEEDS_CLARIFICATION = "needs_clarification"
    DEFERRED_RESOURCE = "deferred_resource"


@dataclass(frozen=True)
class DecisionReport:
    """Structured decision output suitable for audit logs and UI review."""

    status: DecisionStatus
    understood: UnderstoodGoal
    plan: DecomposedPlan | None
    estimate: PlanEstimate | None
    reasons: tuple[str, ...]
    reasoning: ReasoningReport | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "understood": self.understood.to_dict(),
            "plan": self.plan.to_dict() if self.plan else None,
            "estimate": self.estimate.to_dict() if self.estimate else None,
            "reasons": list(self.reasons),
            "reasoning": self.reasoning.to_dict() if self.reasoning else None,
        }


class DecisionEngine:
    """Choose whether a request is ready for a later execution boundary."""

    def __init__(
        self,
        *,
        understanding: GoalUnderstandingEngine | None = None,
        decomposer: GoalDecomposer | None = None,
        estimator: ResourceEstimator | None = None,
        reasoner: RuleEngine | None = None,
        minimum_confidence: float = 0.50,
    ) -> None:
        if not 0.0 <= minimum_confidence <= 1.0:
            raise ValueError("minimum_confidence must be between 0 and 1")
        self.understanding = understanding or GoalUnderstandingEngine()
        self.decomposer = decomposer or GoalDecomposer(understanding=self.understanding)
        self.estimator = estimator or ResourceEstimator()
        self.reasoner = reasoner or RuleEngine()
        self.minimum_confidence = minimum_confidence

    def decide(
        self,
        text: str,
        *,
        goal_id: str | None = None,
        budget: ResourceBudget | None = None,
        facts: Iterable[Fact] = (),
        rules: Iterable[Rule] = (),
    ) -> DecisionReport:
        """Understand, plan, estimate, and return a non-executing decision."""

        understood = self.understanding.understand(text)
        reasons: list[str] = []
        reasoning = self.reasoner.infer(
            self._base_facts(understood, facts),
            rules,
        )
        if reasoning.has("decision", "blocked"):
            reasons.append("reasoning rules blocked planning for this request")
            return DecisionReport(
                DecisionStatus.NEEDS_CLARIFICATION,
                understood,
                None,
                None,
                tuple(reasons),
                reasoning,
            )
        if understood.intent is GoalIntent.UNKNOWN:
            reasons.append("intent is outside the declared local vocabulary")
        if understood.confidence < self.minimum_confidence:
            reasons.append(
                f"confidence {understood.confidence:.2f} is below "
                f"minimum {self.minimum_confidence:.2f}"
            )
        if reasons:
            return DecisionReport(
                DecisionStatus.NEEDS_CLARIFICATION,
                understood,
                None,
                None,
                tuple(reasons),
                reasoning,
            )

        try:
            plan = self.decomposer.decompose(understood, goal_id=goal_id)
        except (PlanningError, ValueError) as error:
            raise DecisionError(str(error)) from error
        estimate = self.estimator.estimate(plan.plan, budget)
        if not estimate.accepted:
            reasons.extend(
                f"resource budget exceeded: {limit}" for limit in estimate.exceeded_limits
            )
            return DecisionReport(
                DecisionStatus.DEFERRED_RESOURCE,
                understood,
                plan,
                estimate,
                tuple(reasons),
                reasoning,
            )

        reasons.append("plan is structurally valid and within the supplied resource budget")
        reasons.append("no step was executed; an execution boundary must review the plan")
        return DecisionReport(
            DecisionStatus.READY,
            understood,
            plan,
            estimate,
            tuple(reasons),
            reasoning,
        )

    @staticmethod
    def _base_facts(
        understood: UnderstoodGoal,
        extra_facts: Iterable[Fact],
    ) -> tuple[Fact, ...]:
        base = (
            Fact("goal", "understood", source="goal_understanding"),
            Fact("goal.intent", understood.intent.value, source="goal_understanding"),
            Fact("goal.language", understood.language, source="goal_understanding"),
            Fact("goal.confidence", f"{understood.confidence:.2f}", source="goal_understanding"),
        )
        return (*base, *tuple(extra_facts))


__all__ = ["DecisionEngine", "DecisionError", "DecisionReport", "DecisionStatus"]
