"""Local goal understanding and deterministic planning primitives.

This module creates validated plans but never executes actions or accesses the
network. It deliberately requires explicit success conditions rather than
pretending to infer them with an unimplemented language model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable
from uuid import UUID, uuid4


class PlanningError(ValueError):
    """Raised when a goal or plan cannot satisfy its structural contract."""


@dataclass(frozen=True)
class Goal:
    """A goal with explicit, observable success conditions."""

    goal_id: str
    description: str
    success_conditions: tuple[str, ...]

    @classmethod
    def from_text(
        cls,
        description: str,
        success_conditions: Iterable[str],
        *,
        goal_id: str | None = None,
    ) -> Goal:
        """Normalize and validate a goal without claiming semantic inference."""

        normalized_description = description.strip()
        conditions = _normalize_items(success_conditions, "success condition")
        if not normalized_description:
            raise PlanningError("goal description must not be empty")
        if not conditions:
            raise PlanningError("at least one success condition is required")
        identifier = goal_id or str(uuid4())
        _validate_identifier(identifier)
        return cls(identifier, normalized_description, conditions)


@dataclass(frozen=True)
class PlanStep:
    """One declarative step; an execution engine must approve it separately."""

    step_id: str
    action: str
    prerequisites: tuple[str, ...] = ()
    requires_approval: bool = False

    @classmethod
    def create(
        cls,
        step_id: str,
        action: str,
        *,
        prerequisites: Iterable[str] = (),
        requires_approval: bool = False,
    ) -> PlanStep:
        identifier = step_id.strip()
        normalized_action = action.strip()
        dependencies = _normalize_items(prerequisites, "prerequisite")
        if not identifier or not normalized_action:
            raise PlanningError("step_id and action must not be empty")
        if identifier in dependencies:
            raise PlanningError(f"step cannot depend on itself: {identifier}")
        if len(set(dependencies)) != len(dependencies):
            raise PlanningError(f"duplicate prerequisite in step: {identifier}")
        return cls(identifier, normalized_action, dependencies, bool(requires_approval))


@dataclass(frozen=True)
class Plan:
    """Validated topological plan associated with one goal."""

    goal_id: str
    steps: tuple[PlanStep, ...]

    def step_ids(self) -> tuple[str, ...]:
        return tuple(step.step_id for step in self.steps)

    def next_ready_steps(self, completed: Iterable[str] = ()) -> tuple[PlanStep, ...]:
        """Return steps whose prerequisites are complete, preserving plan order."""

        completed_ids = set(completed)
        known = set(self.step_ids())
        unknown = completed_ids - known
        if unknown:
            raise PlanningError(f"completed step is not in plan: {sorted(unknown)[0]}")
        return tuple(
            step
            for step in self.steps
            if step.step_id not in completed_ids and set(step.prerequisites).issubset(completed_ids)
        )


class Planner:
    """Build a stable topological plan from explicitly declared steps."""

    def build(self, goal: Goal, steps: Iterable[PlanStep]) -> Plan:
        candidates = tuple(steps)
        if not candidates:
            raise PlanningError("a plan must contain at least one step")
        ids = [step.step_id for step in candidates]
        if len(ids) != len(set(ids)):
            raise PlanningError("step identifiers must be unique")
        known = set(ids)
        for step in candidates:
            missing = set(step.prerequisites) - known
            if missing:
                raise PlanningError(
                    f"step {step.step_id} references unknown prerequisite {sorted(missing)[0]}"
                )

        remaining = {step.step_id: step for step in candidates}
        ordered: list[PlanStep] = []
        completed: set[str] = set()
        while remaining:
            ready = [
                step
                for step in candidates
                if step.step_id in remaining and set(step.prerequisites).issubset(completed)
            ]
            if not ready:
                cycle = ", ".join(sorted(remaining))
                raise PlanningError(f"plan contains a dependency cycle: {cycle}")
            for step in ready:
                ordered.append(step)
                completed.add(step.step_id)
                del remaining[step.step_id]
        return Plan(goal.goal_id, tuple(ordered))


def _normalize_items(items: Iterable[str], label: str) -> tuple[str, ...]:
    normalized = tuple(item.strip() for item in items)
    if any(not item for item in normalized):
        raise PlanningError(f"{label} must not be empty")
    return normalized


def _validate_identifier(identifier: str) -> None:
    try:
        UUID(identifier)
    except (AttributeError, ValueError):
        if not isinstance(identifier, str) or not identifier or len(identifier) > 128:
            raise PlanningError("identifier must be a UUID or short non-empty string")
