"""Provider-neutral execution loop for AGENT Z.

The runtime is the orchestration layer: an on-device model proposes one typed
action at a time, a registry validates it, an executor performs only registered
handlers, and an observation is returned to the model. Site-specific behavior
belongs in explicit adapters; the runtime never executes arbitrary model-produced
code or provides a cloud fallback.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from typing import Any, Callable, Mapping, Protocol

from .memory import MemoryKind, PersistentMemory
from .state_engine import AgentState, StateEngine
from .tools import ToolCall, ToolError, ToolRegistry, ToolRisk


class AgentRuntimeError(RuntimeError):
    """Raised when the model or execution adapter violates the runtime contract."""


@dataclass(frozen=True)
class ModelDecision:
    """One structured decision returned by an AI model."""

    kind: str
    rationale: str = ""
    tool_name: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    evidence: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in {"tool_call", "finish", "fail"}:
            raise AgentRuntimeError(f"unsupported decision kind: {self.kind}")
        if self.kind == "tool_call" and not self.tool_name:
            raise AgentRuntimeError("tool_call decisions require tool_name")
        if self.kind == "finish" and not self.evidence:
            raise AgentRuntimeError("finish decisions require evidence")


@dataclass(frozen=True)
class ToolObservation:
    """Sanitized result returned by an adapter after a tool call."""

    ok: bool
    summary: str
    data: Mapping[str, Any] = field(default_factory=dict)
    evidence: tuple[str, ...] = ()


class AgentModel(Protocol):
    """Minimal contract for an on-device model implementation."""

    is_local: bool

    def decide(
        self,
        *,
        goal: str,
        history: tuple[Mapping[str, Any], ...],
        available_tools: tuple[str, ...],
    ) -> ModelDecision: ...


class ToolExecutor(Protocol):
    """Execution boundary implemented by trusted, registered adapters."""

    def execute(self, call: ToolCall, *, allow_network: bool = False) -> ToolObservation: ...


Approval = Callable[[ToolCall], bool]


class AgentRuntime:
    """Run a bounded perceive-decide-act-observe loop with explicit audit state."""

    def __init__(
        self,
        *,
        model: AgentModel,
        registry: ToolRegistry,
        executor: ToolExecutor,
        state: StateEngine | None = None,
        memory: PersistentMemory | None = None,
        approval: Approval | None = None,
        max_steps: int = 20,
        allow_network: bool = False,
    ) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        if not isinstance(allow_network, bool):
            raise ValueError("allow_network must be a boolean")
        is_local = getattr(model, "is_local", None)
        if not isinstance(is_local, bool):
            raise AgentRuntimeError("models must explicitly declare is_local as a boolean")
        if not is_local and not allow_network:
            raise AgentRuntimeError(
                "non-local model inference requires explicit allow_network=True"
            )
        self.model = model
        self.registry = registry
        bind_tool_registry = getattr(model, "bind_tool_registry", None)
        if callable(bind_tool_registry):
            bind_tool_registry(registry)
        self.executor = executor
        self.state = state or StateEngine()
        self.memory = memory
        self.approval = approval or (lambda _call: False)
        self.max_steps = max_steps
        self.allow_network = allow_network

    def run(self, goal: str, *, task_id: str | None = None) -> dict[str, Any]:
        """Run one task and return a JSON-compatible audit/result report."""

        task = self.state.create_task(goal, task_id=task_id)
        memory_ids: list[str] = []
        if self.memory is not None:
            memory_ids.append(
                self._remember(task.task_id, "task_started", {"goal": goal}, confidence=1.0)
            )
        self.state.transition(task.task_id, AgentState.READY, reason="runtime_started")
        self.state.transition(task.task_id, AgentState.PLANNING, reason="model_planning")
        history: list[Mapping[str, Any]] = []

        for step_number in range(1, self.max_steps + 1):
            try:
                decision = self.model.decide(
                    goal=goal,
                    history=tuple(history),
                    available_tools=self.registry.available_names(allow_network=self.allow_network),
                )
                if not isinstance(decision, ModelDecision):
                    raise AgentRuntimeError("model returned an invalid decision type")
            except Exception as error:
                reason = "model decision failed"
                history.append(
                    {
                        "step": step_number,
                        "error": reason,
                        "error_type": type(error).__name__,
                    }
                )
                self.state.transition(
                    task.task_id,
                    AgentState.FAILED,
                    reason="model_decision_error",
                    metadata={"error_type": type(error).__name__},
                )
                self._remember_result(
                    memory_ids,
                    task.task_id,
                    "task_failed",
                    {"reason": reason, "error_type": type(error).__name__},
                    confidence=0.0,
                )
                return self._report(task.task_id, history, "failed", (), memory_ids)
            history.append({"step": step_number, "decision": asdict(decision)})

            if decision.kind == "finish":
                observed_evidence = {
                    str(item)
                    for entry in history
                    if isinstance(entry.get("observation"), Mapping)
                    and entry["observation"].get("ok") is True
                    for item in entry["observation"].get("evidence", ())
                }
                claimed_evidence = set(decision.evidence)
                if not observed_evidence or not claimed_evidence.issubset(observed_evidence):
                    reason = (
                        "finish rejected: evidence must come from a successful tool observation"
                    )
                    history.append({"step": step_number, "error": reason})
                    self.state.transition(
                        task.task_id,
                        AgentState.FAILED,
                        reason="unverified_finish_rejected",
                        metadata={"claimed_evidence": list(decision.evidence)},
                    )
                    self._remember_result(
                        memory_ids,
                        task.task_id,
                        "task_failed",
                        {"reason": reason, "claimed_evidence": list(decision.evidence)},
                        confidence=0.0,
                    )
                    return self._report(task.task_id, history, "failed", (), memory_ids)
                self.state.transition(
                    task.task_id,
                    AgentState.OBSERVING,
                    reason="model_submitted_result",
                    metadata={"step": step_number},
                )
                self.state.transition(
                    task.task_id,
                    AgentState.SUCCEEDED,
                    reason="evidence_present",
                    metadata={"evidence": list(decision.evidence)},
                )
                self._remember_result(
                    memory_ids,
                    task.task_id,
                    "task_succeeded",
                    {"evidence": list(decision.evidence)},
                    confidence=1.0,
                )
                return self._report(
                    task.task_id, history, "succeeded", decision.evidence, memory_ids
                )

            if decision.kind == "fail":
                self.state.transition(
                    task.task_id,
                    AgentState.FAILED,
                    reason=decision.rationale or "model_requested_failure",
                    metadata={"step": step_number},
                )
                self._remember_result(
                    memory_ids,
                    task.task_id,
                    "task_failed",
                    {"rationale": decision.rationale, "evidence": list(decision.evidence)},
                    confidence=0.0,
                )
                return self._report(task.task_id, history, "failed", decision.evidence, memory_ids)

            try:
                spec = self.registry.get(decision.tool_name or "")
                proposed_call = ToolCall(
                    spec.name,
                    spec.version,
                    dict(decision.arguments),
                    spec.risk == ToolRisk.EXTERNAL_SIDE_EFFECT,
                    spec.retry_policy,
                    approved=False,
                    network_access=spec.network_access,
                )
                if proposed_call.network_access and not self.allow_network:
                    self.registry.validate_call(
                        proposed_call.tool_name,
                        proposed_call.arguments,
                        allow_network=False,
                    )
                if proposed_call.requires_approval and not self.approval(proposed_call):
                    self.state.transition(
                        task.task_id,
                        AgentState.WAITING_APPROVAL,
                        reason="explicit_approval_required",
                        metadata={"tool": proposed_call.tool_name},
                    )
                    self._remember_result(
                        memory_ids,
                        task.task_id,
                        "waiting_approval",
                        {"tool": proposed_call.tool_name},
                        confidence=1.0,
                    )
                    return self._report(task.task_id, history, "waiting_approval", (), memory_ids)
                call = self.registry.validate_call(
                    proposed_call.tool_name,
                    proposed_call.arguments,
                    approved=proposed_call.requires_approval,
                    allow_network=self.allow_network,
                )
            except ToolError as error:
                history.append({"step": step_number, "error": str(error)})
                continue

            self.state.transition(
                task.task_id,
                AgentState.EXECUTING,
                reason="validated_tool_call",
                metadata={"tool": call.tool_name, "step": step_number},
            )
            try:
                if call.network_access:
                    observation = self.executor.execute(call, allow_network=self.allow_network)
                else:
                    observation = self.executor.execute(call)
                if not isinstance(observation, ToolObservation):
                    raise AgentRuntimeError("tool executor returned an invalid observation type")
            except Exception as error:
                observation = ToolObservation(
                    False,
                    "tool executor failed",
                    {"error_type": type(error).__name__},
                    (),
                )
            history.append({"step": step_number, "observation": asdict(observation)})
            self.state.transition(
                task.task_id,
                AgentState.OBSERVING,
                reason="tool_observation_received",
                metadata={"ok": observation.ok, "tool": call.tool_name},
            )
            self.state.transition(
                task.task_id,
                AgentState.EXECUTING,
                reason="continue_after_observation",
            )
            self.state.transition(
                task.task_id,
                AgentState.OBSERVING,
                reason="prepare_next_decision",
            )
            self.state.transition(
                task.task_id,
                AgentState.PLANNING,
                reason="replan_after_observation",
            )

        self.state.transition(task.task_id, AgentState.FAILED, reason="step_budget_exhausted")
        self._remember_result(
            memory_ids,
            task.task_id,
            "step_budget_exhausted",
            {"max_steps": self.max_steps},
            confidence=0.0,
        )
        return self._report(task.task_id, history, "failed", (), memory_ids)

    def _report(
        self,
        task_id: str,
        history: list[Mapping[str, Any]],
        status: str,
        evidence: tuple[str, ...],
        memory_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "task_id": task_id,
            "status": status,
            "evidence": list(evidence),
            "memory_ids": list(memory_ids or []),
            "history": history,
            "state": self.state.get_task(task_id).to_dict(),
            "audit": [
                {
                    "sequence": event.sequence,
                    "from_state": event.from_state.value if event.from_state else None,
                    "to_state": event.to_state.value,
                    "reason": event.reason,
                    "metadata": event.metadata,
                }
                for event in self.state.events(task_id)
            ],
        }

    def _remember_result(
        self,
        memory_ids: list[str],
        task_id: str,
        event: str,
        details: Mapping[str, Any],
        *,
        confidence: float,
    ) -> None:
        if self.memory is not None:
            memory_ids.append(self._remember(task_id, event, details, confidence=confidence))

    def _remember(
        self,
        task_id: str,
        event: str,
        details: Mapping[str, Any],
        *,
        confidence: float,
    ) -> str:
        if self.memory is None:
            raise AgentRuntimeError("memory is not configured")
        record = self.memory.add(
            MemoryKind.EPISODIC,
            json.dumps({"event": event, **details}, ensure_ascii=False, sort_keys=True),
            source=f"runtime:{task_id}",
            confidence=confidence,
        )
        return record.memory_id
