"""Bounded plan execution and progress monitoring for AGENT Z.

The engine executes only through a supplied trusted step adapter. It does not
interpret model text as code, does not create subprocesses, and does not access
the network by itself. Android and tool-specific adapters are added separately.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
import time
from typing import Any, Callable, Iterable, Protocol

from .planning import Plan, PlanStep


class ExecutionError(RuntimeError):
    """Raised for invalid execution contracts."""


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    WAITING_APPROVAL = "waiting_approval"
    CANCELLED = "cancelled"


@dataclass
class CancellationToken:
    """Cooperative cancellation signal shared with a trusted step adapter."""

    _cancelled: bool = field(default=False, init=False)
    _deadline: float | None = field(default=None, init=False)
    _run_deadline: float | None = field(default=None, init=False)

    def cancel(self) -> None:
        self._cancelled = True

    def start_step(self, timeout_seconds: float | None = None) -> None:
        """Start a cooperative deadline for the next adapter invocation."""

        self._deadline = time.monotonic() + timeout_seconds if timeout_seconds is not None else None

    def clear_deadline(self) -> None:
        self._deadline = None

    def start_run(self, timeout_seconds: float | None = None) -> None:
        """Start a cooperative deadline shared by all steps in one run."""

        self._run_deadline = (
            time.monotonic() + timeout_seconds if timeout_seconds is not None else None
        )

    @property
    def is_expired(self) -> bool:
        now = time.monotonic()
        return any(
            deadline is not None and now >= deadline
            for deadline in (self._deadline, self._run_deadline)
        )

    @property
    def is_step_expired(self) -> bool:
        """Whether the current step deadline has expired."""

        return self._deadline is not None and time.monotonic() >= self._deadline

    def raise_if_cancelled(self) -> None:
        """Allow a cooperative adapter to stop before producing an effect."""

        if self.is_cancelled or self.is_expired:
            raise ExecutionError("step cancellation or timeout requested")

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled or self.is_expired


@dataclass(frozen=True)
class StepObservation:
    ok: bool
    summary: str
    evidence: tuple[str, ...] = ()
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StepExecution:
    step_id: str
    status: StepStatus
    summary: str
    evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data


@dataclass(frozen=True)
class ProgressEvent:
    sequence: int
    step_id: str
    status: StepStatus
    summary: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data


@dataclass(frozen=True)
class ExecutionReport:
    plan_id: str
    status: StepStatus
    steps: tuple[StepExecution, ...]
    events: tuple[ProgressEvent, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "status": self.status.value,
            "steps": [step.to_dict() for step in self.steps],
            "events": [event.to_dict() for event in self.events],
        }


class StepRunner(Protocol):
    def __call__(self, step: PlanStep, cancellation: CancellationToken) -> StepObservation: ...


ApprovalGate = Callable[[PlanStep], bool]
ProgressListener = Callable[[ProgressEvent], None]
StepCompleteListener = Callable[[StepExecution], None]


class ExecutionEngine:
    """Execute a validated plan sequentially with an auditable progress stream."""

    def __init__(self, *, step_timeout_seconds: float | None = None) -> None:
        if step_timeout_seconds is not None and step_timeout_seconds <= 0:
            raise ValueError("step_timeout_seconds must be positive")
        self.step_timeout_seconds = step_timeout_seconds

    def execute(
        self,
        plan: Plan,
        runner: StepRunner,
        *,
        approval: ApprovalGate | None = None,
        cancellation: CancellationToken | None = None,
        on_progress: ProgressListener | None = None,
        require_evidence: bool = False,
        completed_steps: Iterable[str] = (),
        on_step_complete: StepCompleteListener | None = None,
        total_timeout_seconds: float | None = None,
    ) -> ExecutionReport:
        if total_timeout_seconds is not None and total_timeout_seconds <= 0:
            raise ValueError("total_timeout_seconds must be positive")
        token = cancellation or CancellationToken()
        run_deadline = (
            time.monotonic() + total_timeout_seconds if total_timeout_seconds is not None else None
        )
        token.start_run(total_timeout_seconds)
        approve = approval or (lambda _step: False)
        results: list[StepExecution] = []
        events: list[ProgressEvent] = []
        completed: set[str] = set()
        restored = set(completed_steps)
        known_ids = {step.step_id for step in plan.steps}
        if not restored.issubset(known_ids):
            unknown = sorted(restored - known_ids)[0]
            raise ExecutionError(f"checkpoint references unknown step: {unknown}")

        for step in plan.steps:
            if step.step_id in restored:
                restored_result = StepExecution(
                    step.step_id,
                    StepStatus.SUCCEEDED,
                    "restored from checkpoint",
                    (f"checkpoint:{step.step_id}",),
                )
                self._record(
                    events,
                    step.step_id,
                    StepStatus.SUCCEEDED,
                    restored_result.summary,
                    on_progress,
                )
                results.append(restored_result)
                completed.add(step.step_id)
                if on_step_complete:
                    on_step_complete(restored_result)
                continue
            if run_deadline is not None and time.monotonic() >= run_deadline:
                summary = "total execution timeout exceeded"
                self._record(events, step.step_id, StepStatus.FAILED, summary, on_progress)
                results.append(StepExecution(step.step_id, StepStatus.FAILED, summary))
                return self._cancel_remaining(plan, step.step_id, results, events, on_progress)
            if token.is_cancelled:
                self._record(
                    events,
                    step.step_id,
                    StepStatus.CANCELLED,
                    "execution cancelled before step started",
                    on_progress,
                )
                results.append(
                    StepExecution(step.step_id, StepStatus.CANCELLED, "cancelled before start")
                )
                if on_step_complete:
                    on_step_complete(results[-1])
                return self._report(plan, StepStatus.CANCELLED, results, events)

            missing = set(step.prerequisites) - completed
            if missing:
                summary = f"prerequisites not completed: {sorted(missing)[0]}"
                self._record(events, step.step_id, StepStatus.FAILED, summary, on_progress)
                results.append(StepExecution(step.step_id, StepStatus.FAILED, summary))
                return self._cancel_remaining(plan, step.step_id, results, events, on_progress)

            if step.requires_approval and not approve(step):
                summary = "explicit user approval required"
                self._record(
                    events,
                    step.step_id,
                    StepStatus.WAITING_APPROVAL,
                    summary,
                    on_progress,
                )
                results.append(StepExecution(step.step_id, StepStatus.WAITING_APPROVAL, summary))
                if on_step_complete:
                    on_step_complete(results[-1])
                return self._report(plan, StepStatus.WAITING_APPROVAL, results, events)

            self._record(events, step.step_id, StepStatus.RUNNING, "step started", on_progress)
            token.start_step(self.step_timeout_seconds)
            try:
                observation = runner(step, token)
            except Exception as error:  # adapters must convert expected failures to observations
                observation = StepObservation(False, f"adapter error: {error}")
            timed_out = token.is_step_expired
            run_timed_out = run_deadline is not None and time.monotonic() >= run_deadline
            token.clear_deadline()

            if timed_out:
                observation = StepObservation(False, "step timeout exceeded")
            elif run_timed_out:
                observation = StepObservation(False, "execution timeout exceeded")
            elif token.is_cancelled:
                self._record(
                    events,
                    step.step_id,
                    StepStatus.CANCELLED,
                    "step cancelled during execution",
                    on_progress,
                )
                results.append(
                    StepExecution(
                        step.step_id,
                        StepStatus.CANCELLED,
                        "step cancelled during execution",
                        observation.evidence,
                    )
                )
                if on_step_complete:
                    on_step_complete(results[-1])
                return self._cancel_remaining(
                    plan,
                    step.step_id,
                    results,
                    events,
                    on_progress,
                    final_status=StepStatus.CANCELLED,
                )
            elif observation.ok and require_evidence and not observation.evidence:
                observation = StepObservation(False, "success evidence required")

            final_status = StepStatus.SUCCEEDED if observation.ok else StepStatus.FAILED
            self._record(events, step.step_id, final_status, observation.summary, on_progress)
            results.append(
                StepExecution(step.step_id, final_status, observation.summary, observation.evidence)
            )
            if on_step_complete:
                on_step_complete(results[-1])
            if not observation.ok:
                return self._cancel_remaining(plan, step.step_id, results, events, on_progress)
            completed.add(step.step_id)

        return self._report(plan, StepStatus.SUCCEEDED, results, events)

    def _cancel_remaining(
        self,
        plan: Plan,
        last_step_id: str,
        results: list[StepExecution],
        events: list[ProgressEvent],
        listener: ProgressListener | None,
        *,
        final_status: StepStatus = StepStatus.FAILED,
    ) -> ExecutionReport:
        seen = {result.step_id for result in results}
        for step in plan.steps:
            if step.step_id not in seen:
                summary = f"not started after {last_step_id} stopped"
                self._record(events, step.step_id, StepStatus.CANCELLED, summary, listener)
                results.append(StepExecution(step.step_id, StepStatus.CANCELLED, summary))
        return self._report(plan, final_status, results, events)

    @staticmethod
    def _record(
        events: list[ProgressEvent],
        step_id: str,
        status: StepStatus,
        summary: str,
        listener: ProgressListener | None,
    ) -> None:
        event = ProgressEvent(len(events) + 1, step_id, status, summary)
        events.append(event)
        if listener:
            listener(event)

    @staticmethod
    def _report(
        plan: Plan,
        status: StepStatus,
        results: list[StepExecution],
        events: list[ProgressEvent],
    ) -> ExecutionReport:
        return ExecutionReport(plan.goal_id, status, tuple(results), tuple(events))
