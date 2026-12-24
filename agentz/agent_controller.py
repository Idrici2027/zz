"""High-level local agent controller for AGENT Z.

The controller owns task identity, lifecycle transitions, durable episodic
memory, and state checkpoints. Planning and tool execution remain delegated to
explicit lower-level components.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Iterable, Mapping
from uuid import uuid4

from .checkpoint_store import CheckpointStore, ExecutionCheckpoint
from .bilingual_model import BilingualCodeModel
from .execution import CancellationToken
from .guardrails import Guardrails
from .identity import AccessController, Principal, Role
from .cache_router import ModelRouter, ResponseCache
from .observability import Trace, TraceStore
from .profile import AgentProfile, DEFAULT_PROFILE
from .rag import KnowledgeBase
from .memory import MemoryKind, PersistentMemory
from .local_model import LocalModel
from .orchestration import RequestExecutionReport, RequestExecutor, ToolBinding
from .resource_estimation import ResourceBudget
from .reasoning import Fact, Rule
from .runtime import ModelDecision
from .state_engine import AgentState, StateEngine, TaskSnapshot
from .mobile_bindings import bind_local_plan


@dataclass(frozen=True)
class AgentRunReport:
    """Auditable result of one complete local agent lifecycle."""

    task: TaskSnapshot
    request: RequestExecutionReport
    memory_ids: tuple[str, ...]
    knowledge_sources: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "task": self.task.to_dict(),
            "request": self.request.to_dict(),
            "memory_ids": list(self.memory_ids),
            "knowledge_sources": list(self.knowledge_sources),
        }


class AgentController:
    """Run a request through lifecycle, decision, execution, and memory."""

    def __init__(
        self,
        *,
        request_executor: RequestExecutor,
        state: StateEngine | None = None,
        checkpoint_store: CheckpointStore | None = None,
        memory: PersistentMemory | None = None,
        local_model: LocalModel | None = None,
        guardrails: Guardrails | None = None,
        access: AccessController | None = None,
        profile: AgentProfile | None = None,
        knowledge: KnowledgeBase | None = None,
        model_router: ModelRouter | None = None,
        decision_cache: ResponseCache[ModelDecision] | None = None,
        trace_store: TraceStore | None = None,
    ) -> None:
        self.request_executor = request_executor
        self.state = state or StateEngine()
        self.checkpoint_store = checkpoint_store
        self.memory = memory
        self.local_model = local_model if local_model is not None else BilingualCodeModel()
        self.guardrails = guardrails or Guardrails()
        self.access = access or AccessController(Principal("local-agent", Role.ADMIN))
        self.profile = profile or DEFAULT_PROFILE
        self.knowledge = knowledge
        self.model_router = model_router or ModelRouter()
        self.decision_cache = decision_cache or ResponseCache()
        self.trace_store = trace_store
        self.last_knowledge_sources: tuple[str, ...] = ()
        if getattr(self.local_model, "is_local", False) is not True:
            raise ValueError(
                "AgentController requires a model that explicitly declares is_local=True"
            )

    def run(
        self,
        text: str,
        *,
        bindings: Mapping[str, ToolBinding],
        task_id: str | None = None,
        budget: ResourceBudget | None = None,
        approval=None,
        cancellation: CancellationToken | None = None,
        resume: bool = False,
        facts: Iterable[Fact] = (),
        rules: Iterable[Rule] = (),
        allow_network: bool = False,
    ) -> AgentRunReport:
        """Run or resume one task and persist each lifecycle boundary."""

        text = self.guardrails.filter_input(text)
        if not isinstance(allow_network, bool):
            raise ValueError("allow_network must be a boolean")
        identifier = task_id or "agent-task"
        resumed = False
        if resume and self.checkpoint_store is not None:
            self.state.restore_from(self.checkpoint_store.load())
            try:
                self.state.get_task(identifier)
                resumed = True
            except KeyError:
                raise ValueError(f"no task checkpoint exists for: {identifier}") from None

        if not resumed:
            try:
                existing = self.state.get_task(identifier)
            except KeyError:
                existing = None
            if existing is not None and existing.state in {
                AgentState.SUCCEEDED,
                AgentState.FAILED,
                AgentState.CANCELLED,
            }:
                request = self.request_executor.run(
                    text,
                    bindings=bindings,
                    budget=budget,
                    approval=approval,
                    cancellation=cancellation,
                    request_id=identifier,
                    resume=False,
                    facts=facts,
                    rules=rules,
                    allow_network=allow_network,
                )
                return AgentRunReport(existing, request, (), self.last_knowledge_sources)
            if existing is None:
                self.state.create_task(text, task_id=identifier)
                self._persist()
                self.state.transition(identifier, AgentState.READY, reason="request_received")
                self._persist()
                self.state.transition(identifier, AgentState.PLANNING, reason="decision_started")
                self._persist()

        if self.state.get_task(identifier).state is AgentState.READY:
            self.state.transition(identifier, AgentState.PLANNING, reason="decision_started")
            self._persist()

        memory_ids: list[str] = []
        memory_ids.append(self._remember(identifier, "task_started", {"goal": text}))

        if self.state.get_task(identifier).state is AgentState.PLANNING:
            request = self.request_executor.run(
                text,
                bindings=bindings,
                budget=budget,
                approval=approval,
                cancellation=cancellation,
                request_id=identifier,
                resume=resume,
                facts=facts,
                rules=rules,
                allow_network=allow_network,
            )
            if request.execution is not None:
                self.state.transition(identifier, AgentState.EXECUTING, reason="plan_accepted")
                self._persist()
        else:
            request = self.request_executor.run(
                text,
                bindings=bindings,
                budget=budget,
                approval=approval,
                cancellation=cancellation,
                request_id=identifier,
                resume=resume,
                facts=facts,
                rules=rules,
                allow_network=allow_network,
            )

        target = self._target_state(request)
        current = self.state.get_task(identifier).state
        if current is AgentState.EXECUTING and target is AgentState.WAITING_APPROVAL:
            self.state.transition(
                identifier, AgentState.WAITING_APPROVAL, reason="approval_required"
            )
        elif current is AgentState.WAITING_APPROVAL and target is AgentState.WAITING_APPROVAL:
            pass
        elif current is AgentState.WAITING_APPROVAL and target is AgentState.CANCELLED:
            self.state.transition(identifier, AgentState.CANCELLED, reason="request_cancelled")
        elif current is AgentState.WAITING_APPROVAL:
            self.state.transition(identifier, AgentState.EXECUTING, reason="approval_granted")
            self._persist()
            self.state.transition(
                identifier, AgentState.OBSERVING, reason="execution_report_received"
            )
            self.state.transition(identifier, target, reason=f"request_{request.status}")
        elif current is AgentState.EXECUTING:
            self.state.transition(
                identifier, AgentState.OBSERVING, reason="execution_report_received"
            )
            self.state.transition(identifier, target, reason=f"request_{request.status}")
        elif current is AgentState.PLANNING:
            self.state.transition(identifier, target, reason=f"decision_{request.status}")
        self._persist()

        memory_ids.append(self._remember(identifier, "task_finished", {"status": request.status}))
        return AgentRunReport(
            self.state.get_task(identifier),
            request,
            tuple(memory_ids),
            self.last_knowledge_sources,
        )

    def run_autonomous(
        self,
        text: str,
        *,
        task_id: str | None = None,
        budget: ResourceBudget | None = None,
        approval=None,
        cancellation: CancellationToken | None = None,
        resume: bool = False,
        facts: Iterable[Fact] = (),
        rules: Iterable[Rule] = (),
        allow_network: bool = False,
    ) -> AgentRunReport:
        """Choose a registered tool locally, bind the plan, and execute it."""

        text = self.guardrails.filter_input(text)
        if not isinstance(allow_network, bool):
            raise ValueError("allow_network must be a boolean")
        available_tools = self.request_executor.registry.available_names(
            allow_network=allow_network
        )
        if self.knowledge is not None:
            retrieved = self.knowledge.retrieve(
                text, access_tags=self.access.allowed_knowledge_tags()
            )
            self.last_knowledge_sources = tuple(item.chunk.source for item in retrieved)
        else:
            self.last_knowledge_sources = ()
        route = self.model_router.choose(text)
        trace = Trace(uuid4().hex, "agent.run", attributes={"route": route.route.value})
        cache_key = self.decision_cache.key(
            text + "|" + ",".join(available_tools), policy_version=self.profile.version
        )
        decision = self.decision_cache.get_or_set(
            cache_key,
            lambda: self.local_model.decide(
                goal=text,
                history=(),
                available_tools=available_tools,
            ),
        )
        planned = self.request_executor.decision.decide(
            text,
            budget=budget,
            facts=facts,
            rules=rules,
        )
        bindings: dict[str, ToolBinding] = {}
        if decision.kind == "tool_call" and decision.tool_name and planned.plan is not None:
            self.access.require_tool(decision.tool_name)
            bindings = bind_local_plan(
                planned.plan.plan,
                ToolBinding(decision.tool_name, decision.arguments),
            )
        report = self.run(
            text,
            bindings=bindings,
            task_id=task_id,
            budget=budget,
            approval=approval,
            cancellation=cancellation,
            resume=resume,
            facts=facts,
            rules=rules,
            allow_network=allow_network,
        )
        if self.trace_store is not None:
            self.trace_store.append(
                trace.finish(
                    "succeeded" if report.task.state is AgentState.SUCCEEDED else "finished",
                    task_id=report.task.task_id,
                    request_status=report.request.status,
                )
            )
        return report

    def sanitize_output(self, text: object) -> str:
        """Return display-safe text without changing execution evidence."""

        return self.guardrails.filter_output(str(text))

    def reject_approval(self, task_id: str, *, reason: str = "approval_rejected") -> TaskSnapshot:
        """Reject a waiting task without invoking any bound tool."""

        task = self.state.get_task(task_id)
        if task.state is not AgentState.WAITING_APPROVAL:
            raise ValueError("task is not waiting for approval")
        updated = self.state.transition(task_id, AgentState.FAILED, reason=reason)
        self._persist()
        self._remember(task_id, "approval_rejected", {"reason": reason})
        return updated

    def resolve_unknown(
        self,
        task_id: str,
        *,
        succeeded: bool,
        evidence: str = "",
        reason: str = "user_verified_effect",
    ) -> TaskSnapshot:
        """Resolve an interrupted task only after an explicit user decision."""

        task = self.state.get_task(task_id)
        if task.state is not AgentState.UNKNOWN:
            raise ValueError("task is not in unknown state")
        normalized_evidence = evidence.strip()
        if succeeded and not normalized_evidence:
            raise ValueError("successful unknown resolution requires evidence")
        target = AgentState.SUCCEEDED if succeeded else AgentState.FAILED
        updated = self.state.transition(
            task_id,
            target,
            reason=reason,
            metadata={"evidence": normalized_evidence} if normalized_evidence else None,
        )
        execution_store = getattr(self.request_executor, "checkpoint_store", None)
        if execution_store is not None:
            try:
                checkpoint = execution_store.load()
            except Exception:
                checkpoint = None
            if checkpoint is not None and checkpoint.request_id == task_id:
                execution_store.save(
                    ExecutionCheckpoint(
                        checkpoint.request_id,
                        checkpoint.plan_id,
                        checkpoint.completed_steps,
                        status="succeeded" if succeeded else "failed",
                        attempts=checkpoint.attempts,
                        request_fingerprint=checkpoint.request_fingerprint,
                    )
                )
        self._persist()
        self._remember(
            task_id,
            "unknown_resolved",
            {"status": target.value, "evidence": normalized_evidence},
        )
        return updated

    @staticmethod
    def _target_state(request: RequestExecutionReport) -> AgentState:
        if request.status == "succeeded":
            return AgentState.SUCCEEDED
        if request.status == "waiting_approval":
            return AgentState.WAITING_APPROVAL
        if request.status == "cancelled":
            return AgentState.CANCELLED
        if request.status == "unknown":
            return AgentState.UNKNOWN
        return AgentState.FAILED

    def _persist(self) -> None:
        if self.checkpoint_store is not None:
            self.checkpoint_store.save(self.state)

    def _remember(self, task_id: str, event: str, details: Mapping[str, Any]) -> str:
        if self.memory is None:
            return ""
        record = self.memory.add(
            MemoryKind.EPISODIC,
            json.dumps({"event": event, **details}, ensure_ascii=False, sort_keys=True),
            source=f"agent:{task_id}",
        )
        return record.memory_id


__all__ = ["AgentController", "AgentRunReport"]
