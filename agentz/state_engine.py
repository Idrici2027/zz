"""Deterministic local state engine for AGENT Z tasks.

This module owns lifecycle state only. It does not plan, execute tools, access the
network, or perform inference. Those responsibilities must be connected through
explicit interfaces in later components.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
import json
from typing import Any, Callable, Mapping
from uuid import UUID, uuid4


class AgentState(StrEnum):
    """Lifecycle states for one autonomous task."""

    CREATED = "created"
    READY = "ready"
    PLANNING = "planning"
    WAITING_APPROVAL = "waiting_approval"
    EXECUTING = "executing"
    OBSERVING = "observing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"
    CANCELLED = "cancelled"


_TERMINAL_STATES = frozenset({AgentState.SUCCEEDED, AgentState.FAILED, AgentState.CANCELLED})
_ALLOWED_TRANSITIONS = {
    AgentState.CREATED: frozenset({AgentState.READY, AgentState.CANCELLED}),
    AgentState.READY: frozenset({AgentState.PLANNING, AgentState.CANCELLED}),
    AgentState.PLANNING: frozenset(
        {
            AgentState.WAITING_APPROVAL,
            AgentState.EXECUTING,
            AgentState.OBSERVING,
            AgentState.FAILED,
            AgentState.CANCELLED,
        }
    ),
    AgentState.WAITING_APPROVAL: frozenset(
        {AgentState.EXECUTING, AgentState.FAILED, AgentState.CANCELLED}
    ),
    AgentState.EXECUTING: frozenset(
        {
            AgentState.OBSERVING,
            AgentState.WAITING_APPROVAL,
            AgentState.FAILED,
            AgentState.UNKNOWN,
            AgentState.CANCELLED,
        }
    ),
    AgentState.OBSERVING: frozenset(
        {
            AgentState.PLANNING,
            AgentState.EXECUTING,
            AgentState.SUCCEEDED,
            AgentState.FAILED,
            AgentState.UNKNOWN,
            AgentState.CANCELLED,
        }
    ),
    AgentState.SUCCEEDED: frozenset(),
    AgentState.FAILED: frozenset(),
    AgentState.UNKNOWN: frozenset(
        {AgentState.PLANNING, AgentState.SUCCEEDED, AgentState.FAILED, AgentState.CANCELLED}
    ),
    AgentState.CANCELLED: frozenset(),
}


class StateTransitionError(ValueError):
    """Raised when a task lifecycle transition is invalid."""


@dataclass(frozen=True)
class AuditEvent:
    """One append-only state transition record."""

    sequence: int
    task_id: str
    from_state: AgentState | None
    to_state: AgentState
    reason: str
    version: int
    occurred_at: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class TaskSnapshot:
    """Serializable state belonging to one task."""

    task_id: str
    goal: str
    state: AgentState = AgentState.CREATED
    version: int = 0
    created_at: str = ""
    updated_at: str = ""
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-compatible task data."""

        data = asdict(self)
        data["state"] = self.state.value
        return data


Clock = Callable[[], datetime]


class StateEngine:
    """Own task lifecycle state and append-only local audit events.

    The engine is intentionally small and deterministic. A caller supplies a
    clock for reproducible tests. Checkpoints contain no credentials and can be
    serialized as JSON, but persistence to disk belongs to a later storage layer.
    """

    CHECKPOINT_SCHEMA = 1

    def __init__(self, *, clock: Clock | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._tasks: dict[str, TaskSnapshot] = {}
        self._events: list[AuditEvent] = []

    def create_task(
        self,
        goal: str,
        *,
        task_id: str | None = None,
        context: Mapping[str, Any] | None = None,
    ) -> TaskSnapshot:
        """Create a task in CREATED state without starting execution."""

        normalized_goal = goal.strip()
        if not normalized_goal:
            raise ValueError("goal must not be empty")
        identifier = task_id or str(uuid4())
        self._validate_task_id(identifier)
        if identifier in self._tasks:
            raise ValueError(f"task already exists: {identifier}")
        timestamp = self._timestamp()
        snapshot = TaskSnapshot(
            task_id=identifier,
            goal=normalized_goal,
            created_at=timestamp,
            updated_at=timestamp,
            context=dict(context or {}),
        )
        self._tasks[identifier] = snapshot
        self._append_event(snapshot, None, AgentState.CREATED, "task_created")
        return self.get_task(identifier)

    def get_task(self, task_id: str) -> TaskSnapshot:
        """Return a defensive copy of a task snapshot."""

        try:
            task = self._tasks[task_id]
        except KeyError as exc:
            raise KeyError(f"unknown task: {task_id}") from exc
        return TaskSnapshot(
            task_id=task.task_id,
            goal=task.goal,
            state=task.state,
            version=task.version,
            created_at=task.created_at,
            updated_at=task.updated_at,
            context=dict(task.context),
        )

    def tasks(self) -> tuple[TaskSnapshot, ...]:
        """Return defensive copies of all tasks in deterministic insertion order."""

        return tuple(self.get_task(task_id) for task_id in self._tasks)

    def transition(
        self,
        task_id: str,
        to_state: AgentState,
        *,
        reason: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> TaskSnapshot:
        """Apply one allowed lifecycle transition and record its evidence."""

        if not isinstance(to_state, AgentState):
            try:
                to_state = AgentState(to_state)
            except ValueError as exc:
                raise StateTransitionError(f"unknown target state: {to_state}") from exc
        task = self._require_task(task_id)
        normalized_reason = reason.strip()
        if not normalized_reason:
            raise StateTransitionError("transition reason must not be empty")
        if to_state not in _ALLOWED_TRANSITIONS[task.state]:
            raise StateTransitionError(
                f"invalid transition for {task.state.value}: {to_state.value}"
            )
        previous_state = task.state
        task.state = to_state
        task.version += 1
        task.updated_at = self._timestamp()
        self._append_event(task, previous_state, to_state, normalized_reason, metadata)
        return self.get_task(task_id)

    def cancel(self, task_id: str, *, reason: str = "cancelled_by_user") -> TaskSnapshot:
        """Request cancellation through the same audited transition path."""

        return self.transition(task_id, AgentState.CANCELLED, reason=reason)

    def events(self, task_id: str | None = None) -> tuple[AuditEvent, ...]:
        """Return immutable copies of audit events, optionally for one task."""

        selected = (
            self._events if task_id is None else [e for e in self._events if e.task_id == task_id]
        )
        return tuple(selected)

    def checkpoint(self) -> dict[str, Any]:
        """Export all state and audit evidence as JSON-compatible data."""

        return {
            "schema_version": self.CHECKPOINT_SCHEMA,
            "tasks": [task.to_dict() for task in self._tasks.values()],
            "events": [self._event_to_dict(event) for event in self._events],
        }

    def checkpoint_json(self) -> str:
        """Export a deterministic JSON checkpoint."""

        return json.dumps(self.checkpoint(), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_checkpoint(cls, data: Mapping[str, Any], *, clock: Clock | None = None) -> StateEngine:
        """Restore a validated engine from checkpoint data."""

        if data.get("schema_version") != cls.CHECKPOINT_SCHEMA:
            raise ValueError("unsupported checkpoint schema")
        engine = cls(clock=clock)
        tasks = data.get("tasks")
        events = data.get("events")
        if not isinstance(tasks, list) or not isinstance(events, list):
            raise ValueError("checkpoint tasks and events must be lists")
        for raw in tasks:
            task = cls._task_from_dict(raw)
            if task.task_id in engine._tasks:
                raise ValueError("duplicate task in checkpoint")
            engine._tasks[task.task_id] = task
        for raw in events:
            event = cls._event_from_dict(raw)
            if event.task_id not in engine._tasks:
                raise ValueError("event references unknown task")
            engine._events.append(event)
        engine._validate_checkpoint_consistency()
        return engine

    def restore_from(self, restored: StateEngine) -> None:
        """Replace state in place so components sharing this engine stay in sync."""

        if not isinstance(restored, StateEngine):
            raise TypeError("restored must be a StateEngine")
        validated = type(self).from_checkpoint(restored.checkpoint(), clock=self._clock)
        self._tasks = validated._tasks
        self._events = validated._events

    def _require_task(self, task_id: str) -> TaskSnapshot:
        try:
            return self._tasks[task_id]
        except KeyError as exc:
            raise KeyError(f"unknown task: {task_id}") from exc

    def _append_event(
        self,
        task: TaskSnapshot,
        from_state: AgentState | None,
        to_state: AgentState,
        reason: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        self._events.append(
            AuditEvent(
                sequence=len(self._events) + 1,
                task_id=task.task_id,
                from_state=from_state,
                to_state=to_state,
                reason=reason,
                version=task.version,
                occurred_at=task.updated_at,
                metadata=dict(metadata or {}),
            )
        )

    @staticmethod
    def _event_to_dict(event: AuditEvent) -> dict[str, Any]:
        data = asdict(event)
        data["from_state"] = event.from_state.value if event.from_state else None
        data["to_state"] = event.to_state.value
        return data

    @staticmethod
    def _task_from_dict(raw: Any) -> TaskSnapshot:
        if not isinstance(raw, dict):
            raise ValueError("task checkpoint must be an object")
        required = {"task_id", "goal", "state", "version", "created_at", "updated_at", "context"}
        if set(raw) != required:
            raise ValueError("task checkpoint fields do not match schema")
        StateEngine._validate_task_id(raw["task_id"])
        if not isinstance(raw["goal"], str) or not raw["goal"].strip():
            raise ValueError("task goal must be a non-empty string")
        if not isinstance(raw["context"], dict) or not isinstance(raw["version"], int):
            raise ValueError("invalid task checkpoint types")
        return TaskSnapshot(
            task_id=raw["task_id"],
            goal=raw["goal"],
            state=AgentState(raw["state"]),
            version=raw["version"],
            created_at=raw["created_at"],
            updated_at=raw["updated_at"],
            context=dict(raw["context"]),
        )

    @staticmethod
    def _event_from_dict(raw: Any) -> AuditEvent:
        if not isinstance(raw, dict):
            raise ValueError("event checkpoint must be an object")
        required = {
            "sequence",
            "task_id",
            "from_state",
            "to_state",
            "reason",
            "version",
            "occurred_at",
            "metadata",
        }
        if set(raw) != required:
            raise ValueError("event checkpoint fields do not match schema")
        if not isinstance(raw["metadata"], dict) or not isinstance(raw["sequence"], int):
            raise ValueError("invalid event checkpoint types")
        return AuditEvent(
            sequence=raw["sequence"],
            task_id=raw["task_id"],
            from_state=AgentState(raw["from_state"]) if raw["from_state"] else None,
            to_state=AgentState(raw["to_state"]),
            reason=raw["reason"],
            version=raw["version"],
            occurred_at=raw["occurred_at"],
            metadata=dict(raw["metadata"]),
        )

    def _validate_checkpoint_consistency(self) -> None:
        if [event.sequence for event in self._events] != list(range(1, len(self._events) + 1)):
            raise ValueError("event sequence is not contiguous")
        for task in self._tasks.values():
            task_events = [event for event in self._events if event.task_id == task.task_id]
            if not task_events or task_events[0].to_state != AgentState.CREATED:
                raise ValueError("task is missing creation event")
            if task.version != len(task_events) - 1:
                raise ValueError("task version does not match event history")
            if task_events[-1].to_state != task.state:
                raise ValueError("task state does not match event history")

    def _timestamp(self) -> str:
        timestamp = self._clock()
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    @staticmethod
    def _validate_task_id(task_id: str) -> None:
        try:
            UUID(task_id)
        except (ValueError, AttributeError):
            if not isinstance(task_id, str) or not task_id or len(task_id) > 128:
                raise ValueError("task_id must be a UUID or short non-empty string")
