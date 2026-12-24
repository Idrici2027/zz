"""Local deterministic decomposition of understood goals into plan steps.

The decomposer creates a conservative sequential DAG from explicit sequencing
words and success conditions. It never executes a step and never invents a
hidden dependency. A future on-device reasoner can replace the heuristic parser
while preserving the DecomposedPlan contract.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any

from .goal_understanding import GoalUnderstandingEngine, UnderstoodGoal
from .planning import Goal, Plan, PlanStep, Planner, PlanningError


class DecompositionError(ValueError):
    """Raised when an understood goal cannot be safely decomposed."""


@dataclass(frozen=True)
class DecomposedPlan:
    """A goal, its validated plan, and conservative decomposition metadata."""

    goal: Goal
    plan: Plan
    source_text: str
    confidence: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": {
                "goal_id": self.goal.goal_id,
                "description": self.goal.description,
                "success_conditions": list(self.goal.success_conditions),
            },
            "plan": {
                "goal_id": self.plan.goal_id,
                "steps": [asdict(step) for step in self.plan.steps],
            },
            "source_text": self.source_text,
            "confidence": self.confidence,
            "warnings": list(self.warnings),
        }


class GoalDecomposer:
    """Turn one understood goal into an ordered, dependency-checked plan."""

    _SEQUENCE = re.compile(
        r"\s+(?:ثم بعد ذلك|بعد ذلك|وبعدها|ثم|and then|after that|then)\s+|\s*[؛;]\s*",
        re.IGNORECASE,
    )
    _RISK_WORDS = (
        "أرسل",
        "ارفع",
        "انشر",
        "احذف",
        "ادفع",
        "ثبّت",
        "ثبت",
        "send",
        "upload",
        "publish",
        "delete",
        "pay",
        "install",
    )

    def __init__(self, *, understanding: GoalUnderstandingEngine | None = None) -> None:
        self.understanding = understanding or GoalUnderstandingEngine()
        self.planner = Planner()

    def decompose_text(self, text: str, *, goal_id: str | None = None) -> DecomposedPlan:
        """Understand and decompose raw user text without executing anything."""

        return self.decompose(self.understanding.understand(text), goal_id=goal_id)

    def decompose(
        self, understood: UnderstoodGoal, *, goal_id: str | None = None
    ) -> DecomposedPlan:
        """Build a stable DAG and retain uncertainty warnings for later review."""

        goal = understood.to_goal(goal_id=goal_id)
        clauses = self._clauses(understood.objective)
        if not clauses:
            raise DecompositionError("goal produced no actionable clause")

        steps: list[PlanStep] = []
        previous_id: str | None = None
        for index, clause in enumerate(clauses, start=1):
            step_id = f"step-{index:03d}"
            steps.append(
                PlanStep.create(
                    step_id,
                    clause,
                    prerequisites=(previous_id,) if previous_id else (),
                    requires_approval=self._requires_approval(clause),
                )
            )
            previous_id = step_id

        verify_id = f"step-{len(steps) + 1:03d}"
        steps.append(
            PlanStep.create(
                verify_id,
                "Verify success conditions: " + "; ".join(goal.success_conditions),
                prerequisites=(previous_id,) if previous_id else (),
                requires_approval=False,
            )
        )
        try:
            plan = self.planner.build(goal, steps)
        except PlanningError as error:
            raise DecompositionError(str(error)) from error

        warnings = list(understood.warnings)
        warnings.append("decomposition is deterministic and conservative; no step was executed")
        if len(clauses) == 1:
            warnings.append("no explicit sequence was found; a final verification step was added")
        confidence = round(
            max(0.0, understood.confidence - (0.10 if len(clauses) == 1 else 0.0)), 2
        )
        return DecomposedPlan(goal, plan, understood.raw_text, confidence, tuple(warnings))

    def _clauses(self, objective: str) -> tuple[str, ...]:
        clauses = tuple(part.strip(" .،,:؛;") for part in self._SEQUENCE.split(objective))
        return tuple(dict.fromkeys(clause for clause in clauses if clause))

    def _requires_approval(self, clause: str) -> bool:
        lowered = clause.casefold()
        return any(word.casefold() in lowered for word in self._RISK_WORDS)
