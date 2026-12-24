"""AGENT Z: bounded AI-agent orchestration primitives."""

from .audit import AuditEvent, AuditLog, AuditLogError
from .planning import Goal, Plan, PlanStep, Planner, PlanningError
from .checkpoint_store import (
    CheckpointStore,
    CheckpointStoreError,
    ExecutionCheckpoint,
    ExecutionCheckpointStore,
)
from .decomposition import DecomposedPlan, DecompositionError, GoalDecomposer
from .decision import DecisionEngine, DecisionError, DecisionReport, DecisionStatus
from .execution import (
    CancellationToken,
    ExecutionEngine,
    ExecutionError,
    ExecutionReport,
    ProgressEvent,
    StepExecution,
    StepObservation,
    StepStatus,
)
from .goal_understanding import (
    GoalIntent,
    GoalUnderstandingEngine,
    GoalUnderstandingError,
    UnderstoodGoal,
)
from .math_core import MathError, MathShapeError, MathValueError, Matrix, Vector
from .memory import MemoryError, MemoryKind, MemoryRecord, PersistentMemory
from .tensor_core import Tensor, TensorError, TensorIndexError, TensorShapeError
from .runtime import AgentModel, AgentRuntime, AgentRuntimeError, ModelDecision, ToolObservation
from .orchestration import RequestExecutionReport, RequestExecutor, ToolBinding
from .agent_controller import AgentController, AgentRunReport
from .bilingual_model import BilingualCodeModel, LocalPrompt
from .llm_model import ModelProviderError, OpenAICompatibleModel
from .mcp_client import MCPClient, MCPClientError
from .mcp_bridge import MCPBridgeError, MCPToolBridge, MCPToolRouter
from .oauth import OAuthError, OAuthPKCE
from .browser_policy import BrowserPolicy, BrowserPolicyError
from .resource_estimation import (
    PlanEstimate,
    ResourceBudget,
    ResourceEstimationError,
    ResourceEstimator,
    RiskLevel,
    StepEstimate,
)
from .replanning import (
    FailureClass,
    FallbackStep,
    RecoveryAction,
    RecoveryDecision,
    ReplanningEngine,
    ReplanningError,
)
from .reasoning import (
    Derivation,
    Fact,
    ReasoningError,
    ReasoningReport,
    Rule,
    RuleEngine,
)
from .state_engine import (
    AgentState,
    StateEngine,
    StateTransitionError,
    TaskSnapshot,
)
from .task_manager import QueuedTask, TaskManager
from .tools import (
    ToolCall,
    ToolError,
    ToolRegistry,
    ToolRetryPolicy,
    ToolRisk,
    ToolSpec,
    ToolVerificationContract,
    VerificationContractKind,
)
from .verification import ResultVerifier, VerificationReport, VerificationStatus
from .cache_router import ModelRouter, ResponseCache, Route, RouteDecision
from .ingestion import IngestionError, ingest_file
from .observability import Trace, TraceStore
from .profile import AgentProfile, DEFAULT_PROFILE
from .local_llm import LocalOpenAICompatibleModel
from .model_catalog import LocalModelSpec, QWEN25_CODER_15B_Q4_K_M, download_model, sha256
from .evals import EvalCase, EvalResult, EvalSuite
from .guardrails import GuardrailResult, Guardrails
from .identity import AccessController, IdentityError, Principal, Role
from .rag import KnowledgeBase, KnowledgeChunk, Retrieval, RetrievalError

__all__ = [
    "AgentModel",
    "AuditEvent",
    "AuditLog",
    "AuditLogError",
    "AgentRuntime",
    "AgentRuntimeError",
    "AgentController",
    "AgentRunReport",
    "BilingualCodeModel",
    "LocalPrompt",
    "ModelProviderError",
    "OpenAICompatibleModel",
    "MCPClient",
    "MCPClientError",
    "MCPBridgeError",
    "MCPToolBridge",
    "MCPToolRouter",
    "OAuthError",
    "OAuthPKCE",
    "BrowserPolicy",
    "BrowserPolicyError",
    "AgentState",
    "AuditEvent",
    "CheckpointStore",
    "CheckpointStoreError",
    "ExecutionCheckpoint",
    "ExecutionCheckpointStore",
    "ExecutionCheckpointStore",
    "DecomposedPlan",
    "DecompositionError",
    "DecisionEngine",
    "DecisionError",
    "DecisionReport",
    "DecisionStatus",
    "CancellationToken",
    "ExecutionEngine",
    "ExecutionError",
    "ExecutionReport",
    "FailureClass",
    "FallbackStep",
    "Goal",
    "GoalIntent",
    "GoalUnderstandingEngine",
    "GoalUnderstandingError",
    "GoalDecomposer",
    "ModelDecision",
    "RequestExecutionReport",
    "RequestExecutor",
    "MathError",
    "MathShapeError",
    "MathValueError",
    "Matrix",
    "MemoryError",
    "MemoryKind",
    "MemoryRecord",
    "Plan",
    "PlanStep",
    "Planner",
    "PersistentMemory",
    "PlanningError",
    "ProgressEvent",
    "PlanEstimate",
    "ResourceBudget",
    "ResourceEstimationError",
    "ResourceEstimator",
    "RecoveryAction",
    "RecoveryDecision",
    "ReplanningEngine",
    "ReplanningError",
    "Derivation",
    "Fact",
    "ReasoningError",
    "ReasoningReport",
    "Rule",
    "RuleEngine",
    "RiskLevel",
    "StateEngine",
    "StateTransitionError",
    "StepExecution",
    "StepObservation",
    "StepStatus",
    "TaskSnapshot",
    "QueuedTask",
    "TaskManager",
    "Tensor",
    "TensorError",
    "TensorIndexError",
    "TensorShapeError",
    "ToolCall",
    "ToolBinding",
    "ToolError",
    "ToolObservation",
    "ToolRegistry",
    "ToolRisk",
    "ToolRetryPolicy",
    "ToolSpec",
    "ToolVerificationContract",
    "VerificationContractKind",
    "ResultVerifier",
    "VerificationReport",
    "VerificationStatus",
    "AgentProfile",
    "DEFAULT_PROFILE",
    "IngestionError",
    "ModelRouter",
    "ResponseCache",
    "Route",
    "RouteDecision",
    "Trace",
    "TraceStore",
    "ingest_file",
    "LocalModelSpec",
    "LocalOpenAICompatibleModel",
    "QWEN25_CODER_15B_Q4_K_M",
    "download_model",
    "sha256",
    "AccessController",
    "EvalCase",
    "EvalResult",
    "EvalSuite",
    "GuardrailResult",
    "Guardrails",
    "IdentityError",
    "KnowledgeBase",
    "KnowledgeChunk",
    "Principal",
    "Retrieval",
    "RetrievalError",
    "Role",
    "UnderstoodGoal",
    "Vector",
    "StepEstimate",
]
