"""Bounded local task management for AGENT Z.

This layer schedules task identities only. It does not plan goals or execute
 tools; execution remains owned by AgentController and RequestExecutor.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Callable
from typing import Any, Mapping

from .state_engine import AgentState, StateEngine, TaskSnapshot


@dataclass(frozen=True)
class QueuedTask:
    """A task view including the scheduler priority."""

    task: TaskSnapshot
    priority: int
    sequence: int


class TaskManager:
    """Schedule a bounded number of isolated tasks deterministically.

    Tasks remain in ``CREATED`` until claimed. Claiming moves one task to
    ``READY`` and reserves an execution slot. The manager never runs tools and
    never lets one task borrow another task's identity.
    """

    def __init__(self, state: StateEngine, *, max_active: int = 1) -> None:
        if not isinstance(max_active, int) or isinstance(max_active, bool) or max_active < 1:
            raise ValueError("max_active must be a positive integer")
        self.state = state
        self.max_active = max_active
        active = [
            task
            for task in state.tasks()
            if task.state
            not in {
                AgentState.CREATED,
                AgentState.SUCCEEDED,
                AgentState.FAILED,
                AgentState.CANCELLED,
            }
        ]
        if len(active) > max_active:
            raise ValueError("checkpoint has more active tasks than max_active permits")
        active.sort(key=lambda task: self._queued(task).sequence)
        self._active = {task.task_id: self._queued(task).priority for task in active}
        self._next_sequence = self._discover_next_sequence()

    def submit(
        self,
        goal: str,
        *,
        task_id: str | None = None,
        priority: int = 0,
        context: Mapping[str, Any] | None = None,
    ) -> QueuedTask:
        """Add a task without starting it."""

        if not isinstance(priority, int) or isinstance(priority, bool):
            raise ValueError("priority must be an integer")
        sequence = self._next_sequence
        self._next_sequence += 1
        task_context = dict(context or {})
        task_context["queue_priority"] = priority
        task_context["queue_sequence"] = sequence
        task = self.state.create_task(goal, task_id=task_id, context=task_context)
        return QueuedTask(task, priority, sequence)

    def claim_next(self) -> QueuedTask | None:
        """Claim the highest-priority waiting task if a slot is available."""

        if len(self._active) >= self.max_active:
            return None
        candidates = [
            self._queued(task)
            for task in self.state.tasks()
            if task.state is AgentState.CREATED and task.task_id not in self._active
        ]
        if not candidates:
            return None
        selected = min(candidates, key=lambda item: (-item.priority, item.sequence))
        ready = self.state.transition(
            selected.task.task_id,
            AgentState.READY,
            reason="task_claimed",
            metadata={"priority": selected.priority, "queue_sequence": selected.sequence},
        )
        self._active[selected.task.task_id] = selected.priority
        return QueuedTask(ready, selected.priority, selected.sequence)

    def cancel(self, task_id: str, *, reason: str = "cancelled_by_user") -> TaskSnapshot:
        """Cancel a queued or active task and release its slot if necessary."""

        task = self.state.get_task(task_id)
        if task.state in {AgentState.SUCCEEDED, AgentState.FAILED, AgentState.CANCELLED}:
            raise ValueError("task is already terminal")
        cancelled = self.state.cancel(task_id, reason=reason)
        self._active.pop(task_id, None)
        return cancelled

    def release(self, task_id: str) -> TaskSnapshot:
        """Release an active slot only after the task reaches a terminal state."""

        task = self.state.get_task(task_id)
        if task_id not in self._active:
            raise ValueError("task is not active")
        if task.state not in {AgentState.SUCCEEDED, AgentState.FAILED, AgentState.CANCELLED}:
            raise ValueError("task must be terminal before release")
        self._active.pop(task_id)
        return task

    def dispatch_next(self, runner: Callable[..., Any]) -> Any | None:
        """Run the next task through an injected agent runner.

        The runner receives only the claimed task goal and its task identity.
        Terminal reports release the slot; a runner exception cancels the task
        and releases it so a failed dispatch cannot block the queue forever.
        Non-terminal reports, such as waiting for approval, remain active.
        """

        claimed = self.claim_next()
        if claimed is None:
            return None
        task_id = claimed.task.task_id
        try:
            report = runner(claimed.task.goal, task_id=task_id)
        except Exception:
            current = self.state.get_task(task_id)
            if current.state not in {
                AgentState.SUCCEEDED,
                AgentState.FAILED,
                AgentState.CANCELLED,
            }:
                self.state.cancel(task_id, reason="dispatch_failed")
            self._active.pop(task_id, None)
            raise
        task = getattr(report, "task", None)
        if isinstance(task, TaskSnapshot) and task.state in {
            AgentState.SUCCEEDED,
            AgentState.FAILED,
            AgentState.CANCELLED,
        }:
            self.release(task_id)
        return report

    def resume_active(self, task_id: str, runner: Callable[..., Any]) -> Any:
        """Resume a recovered task while preserving its identity and slot.

        ``runner`` must accept ``resume=True`` and should provide any required
        approval callback explicitly. Waiting-approval tasks remain gated by the
        runner; the task manager never grants approval itself.
        """

        if task_id not in self._active:
            raise ValueError("task is not active or recoverable")
        current = self.state.get_task(task_id)
        if current.state in {AgentState.SUCCEEDED, AgentState.FAILED, AgentState.CANCELLED}:
            self._active.pop(task_id, None)
            raise ValueError("task is already terminal")
        try:
            report = runner(current.goal, task_id=task_id, resume=True)
        except Exception:
            latest = self.state.get_task(task_id)
            if latest.state not in {AgentState.SUCCEEDED, AgentState.FAILED, AgentState.CANCELLED}:
                self.state.cancel(task_id, reason="resume_failed")
            self._active.pop(task_id, None)
            raise
        result_task = getattr(report, "task", None)
        if isinstance(result_task, TaskSnapshot) and result_task.state in {
            AgentState.SUCCEEDED,
            AgentState.FAILED,
            AgentState.CANCELLED,
        }:
            self.release(task_id)
        return report

    def active_task_ids(self) -> tuple[str, ...]:
        """Return active task identities in claim order."""

        return tuple(self._active)

    def queued(self) -> tuple[QueuedTask, ...]:
        """Return waiting tasks in the exact order they would be claimed."""

        candidates = [
            self._queued(task)
            for task in self.state.tasks()
            if task.state is AgentState.CREATED and task.task_id not in self._active
        ]
        return tuple(sorted(candidates, key=lambda item: (-item.priority, item.sequence)))

    def _queued(self, task: TaskSnapshot) -> QueuedTask:
        priority = task.context.get("queue_priority", 0)
        sequence = task.context.get("queue_sequence", 0)
        if not isinstance(priority, int) or isinstance(priority, bool):
            raise ValueError(f"invalid queue priority for task: {task.task_id}")
        if not isinstance(sequence, int) or isinstance(sequence, bool):
            raise ValueError(f"invalid queue sequence for task: {task.task_id}")
        return QueuedTask(task, priority, sequence)

    def _discover_next_sequence(self) -> int:
        sequences = []
        for task in self.state.tasks():
            value = task.context.get("queue_sequence")
            if isinstance(value, int) and not isinstance(value, bool):
                sequences.append(value)
        return max(sequences, default=-1) + 1


__all__ = ["QueuedTask", "TaskManager"]
