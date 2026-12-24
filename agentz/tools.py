"""Tool registration and authorization primitives for AGENT Z.

This module validates tool calls but deliberately does not invoke handlers. A
future executor must add isolation, cancellation, resource limits, and result
verification before any external side effect is allowed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Mapping


class ToolError(ValueError):
    """Raised for invalid tool definitions or calls."""


class ToolRisk(StrEnum):
    LOCAL_READ = "local_read"
    LOCAL_WRITE = "local_write"
    EXTERNAL_SIDE_EFFECT = "external_side_effect"


class ToolRetryPolicy(StrEnum):
    SAFE = "safe"
    NEVER = "never"
    UNKNOWN = "unknown"


class ToolIdempotency(StrEnum):
    """Whether repeating a call after an interrupted process is safe."""

    IDEMPOTENT = "idempotent"
    NON_IDEMPOTENT = "non_idempotent"
    UNKNOWN = "unknown"


_JSON_TYPES = {"array", "boolean", "integer", "null", "number", "object", "string"}


class VerificationContractKind(StrEnum):
    ARTIFACT_PATH = "artifact_path"
    URL = "url"
    WORKSPACE_LISTING = "workspace_listing"


@dataclass(frozen=True)
class ToolVerificationContract:
    """Versioned observable-result contract owned by a tool declaration."""

    name: str
    version: str
    kind: VerificationContractKind

    @classmethod
    def create(
        cls, name: str, version: str, kind: VerificationContractKind
    ) -> ToolVerificationContract:
        normalized_name = name.strip()
        normalized_version = version.strip()
        if not normalized_name or not normalized_version:
            raise ToolError("verification contract name and version are required")
        return cls(normalized_name, normalized_version, VerificationContractKind(kind))


@dataclass(frozen=True)
class ToolSpec:
    """Versioned declaration of a tool and its authorization boundary."""

    name: str
    version: str
    description: str
    required_arguments: tuple[str, ...] = ()
    allowed_arguments: tuple[str, ...] = ()
    risk: ToolRisk = ToolRisk.LOCAL_READ
    retry_policy: ToolRetryPolicy = ToolRetryPolicy.UNKNOWN
    idempotency: ToolIdempotency = ToolIdempotency.UNKNOWN
    verification_contract: ToolVerificationContract | None = None
    argument_types: tuple[tuple[str, tuple[str, ...]], ...] = ()
    network_access: bool = False

    @classmethod
    def create(
        cls,
        name: str,
        version: str,
        description: str,
        *,
        required_arguments: tuple[str, ...] = (),
        allowed_arguments: tuple[str, ...] = (),
        risk: ToolRisk = ToolRisk.LOCAL_READ,
        retry_policy: ToolRetryPolicy = ToolRetryPolicy.UNKNOWN,
        idempotency: ToolIdempotency = ToolIdempotency.UNKNOWN,
        verification_contract: ToolVerificationContract | None = None,
        argument_types: Mapping[str, str | tuple[str, ...] | list[str]] | None = None,
        network_access: bool = False,
    ) -> ToolSpec:
        normalized_name = name.strip()
        normalized_version = version.strip()
        normalized_description = description.strip()
        required = tuple(item.strip() for item in required_arguments)
        allowed = tuple(item.strip() for item in allowed_arguments)
        normalized_types: list[tuple[str, tuple[str, ...]]] = []
        if not normalized_name or not normalized_version or not normalized_description:
            raise ToolError("name, version, and description are required")
        if not isinstance(network_access, bool):
            raise ToolError("network_access must be a boolean")
        if any(not item for item in required + allowed):
            raise ToolError("argument names must not be empty")
        if len(set(required)) != len(required) or len(set(allowed)) != len(allowed):
            raise ToolError("argument names must be unique")
        if not set(required).issubset(allowed):
            raise ToolError("required arguments must be allowed arguments")
        for argument, declared in (argument_types or {}).items():
            if isinstance(declared, str):
                types = (declared,)
            elif isinstance(declared, (tuple, list)):
                types = tuple(declared)
            else:
                raise ToolError("argument types must be JSON Schema type names")
            if (
                argument not in allowed
                or not types
                or any(not isinstance(item, str) or item not in _JSON_TYPES for item in types)
            ):
                raise ToolError("argument type declaration is invalid")
            normalized_types.append((argument, types))
        return cls(
            normalized_name,
            normalized_version,
            normalized_description,
            required,
            allowed,
            ToolRisk(risk),
            ToolRetryPolicy(retry_policy),
            ToolIdempotency(idempotency),
            verification_contract,
            tuple(normalized_types),
            network_access,
        )


@dataclass(frozen=True)
class ToolCall:
    """A validated intent to call a registered tool."""

    tool_name: str
    tool_version: str
    arguments: dict[str, Any]
    requires_approval: bool
    retry_policy: ToolRetryPolicy = ToolRetryPolicy.UNKNOWN
    idempotency: ToolIdempotency = ToolIdempotency.UNKNOWN
    approved: bool = False
    network_access: bool = False


class ToolRegistry:
    """Registry that rejects ambiguous or unauthorized tool calls."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ToolError(f"tool already registered: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise ToolError(f"unknown tool: {name}") from exc

    def validate_call(
        self,
        name: str,
        arguments: Mapping[str, Any],
        *,
        approved: bool = False,
        allow_network: bool = False,
    ) -> ToolCall:
        if not isinstance(allow_network, bool):
            raise ToolError("allow_network must be a boolean")
        spec = self.get(name)
        if spec.network_access and not allow_network:
            raise ToolError(f"network access is disabled for tool: {spec.name}")
        provided = dict(arguments)
        provided_names = set(provided)
        missing = set(spec.required_arguments) - provided_names
        unknown = provided_names - set(spec.allowed_arguments)
        if missing:
            raise ToolError(f"missing required argument: {sorted(missing)[0]}")
        if unknown:
            raise ToolError(f"unknown argument: {sorted(unknown)[0]}")
        for argument, expected in spec.argument_types:
            if argument in provided and not any(
                self._matches_type(provided[argument], type_name) for type_name in expected
            ):
                raise ToolError(f"argument has the wrong type: {argument}")
        requires_approval = spec.risk == ToolRisk.EXTERNAL_SIDE_EFFECT
        if requires_approval and not approved:
            raise ToolError(f"explicit approval required for tool: {spec.name}")
        return ToolCall(
            spec.name,
            spec.version,
            provided,
            requires_approval,
            spec.retry_policy,
            spec.idempotency,
            approved=approved,
            network_access=spec.network_access,
        )

    @staticmethod
    def _matches_type(value: Any, expected: str) -> bool:
        if expected == "array":
            return isinstance(value, list)
        if expected == "boolean":
            return isinstance(value, bool)
        if expected == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        if expected == "null":
            return value is None
        if expected == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if expected == "object":
            return isinstance(value, dict)
        return isinstance(value, str)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._tools))

    def available_names(self, *, allow_network: bool = False) -> tuple[str, ...]:
        """Return tools usable under the current network policy."""

        if not isinstance(allow_network, bool):
            raise ToolError("allow_network must be a boolean")
        return tuple(
            sorted(
                name
                for name, spec in self._tools.items()
                if allow_network or not spec.network_access
            )
        )
