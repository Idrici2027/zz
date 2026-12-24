"""Provider-neutral bridge from remote MCP tools to AGENT Z's runtime."""

from __future__ import annotations

import re
from typing import Any, Mapping

from .mcp_client import MCPClient
from .runtime import ToolObservation
from .tools import ToolCall, ToolError, ToolRegistry, ToolRetryPolicy, ToolRisk, ToolSpec


class MCPBridgeError(ValueError):
    """Raised when a remote MCP tool definition cannot be safely registered."""


class MCPToolBridge:
    """Expose one MCP server's tools as approval-gated runtime tools.

    Remote tool annotations are not trusted: every discovered tool is classified
    as an external side effect, is never retried, and requires a user-approved
    ``ToolCall`` before any network call is made.
    """

    _NAMESPACE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
    _MAX_TOOL_NAME = 120
    _MAX_ARGUMENTS = 100

    def __init__(
        self,
        client: MCPClient,
        *,
        namespace: str,
        fallback: Any | None = None,
    ) -> None:
        if not isinstance(namespace, str) or not self._NAMESPACE.fullmatch(namespace):
            raise MCPBridgeError("namespace must be 1-40 ASCII letters, digits, '_' or '-'")
        self.client = client
        self.namespace = namespace
        self.fallback = fallback
        self._remote_names: dict[str, str] = {}
        self._schemas: dict[str, dict[str, Any]] = {}
        self._registry: ToolRegistry | None = None

    def register_tools(
        self, registry: ToolRegistry, *, allow_network: bool = False
    ) -> tuple[str, ...]:
        """Discover, validate and atomically register namespaced remote tools."""

        if not isinstance(allow_network, bool):
            raise MCPBridgeError("allow_network must be a boolean")
        if not allow_network:
            raise MCPBridgeError("network access is disabled; MCP discovery was not started")
        discovered = self.client.list_tools(allow_network=allow_network)
        existing = set(registry.names())
        specs: list[tuple[str, str, dict[str, Any], ToolSpec]] = []
        local_names: set[str] = set()
        for raw in discovered:
            if not isinstance(raw, Mapping):
                raise MCPBridgeError("MCP tool definition must be an object")
            remote_name = raw.get("name")
            if (
                not isinstance(remote_name, str)
                or not remote_name.strip()
                or len(remote_name) > self._MAX_TOOL_NAME
            ):
                raise MCPBridgeError("MCP tool name is missing or too long")
            schema = raw.get("inputSchema")
            if not isinstance(schema, dict) or schema.get("type", "object") != "object":
                raise MCPBridgeError(f"MCP tool {remote_name} must have an object inputSchema")
            properties = schema.get("properties", {})
            required = schema.get("required", [])
            if not isinstance(properties, dict) or not isinstance(required, list):
                raise MCPBridgeError(f"MCP tool {remote_name} has an invalid inputSchema")
            if len(properties) > self._MAX_ARGUMENTS:
                raise MCPBridgeError(f"MCP tool {remote_name} declares too many arguments")
            if any(
                not isinstance(key, str)
                or not key
                or not isinstance(value, dict)
                or ("type" in value and not self._valid_json_type(value["type"]))
                for key, value in properties.items()
            ):
                raise MCPBridgeError(f"MCP tool {remote_name} has malformed argument properties")
            if any(not isinstance(item, str) for item in required):
                raise MCPBridgeError(f"MCP tool {remote_name} has malformed required arguments")
            allowed = tuple(properties)
            required_arguments = tuple(required)
            if len(set(required_arguments)) != len(required_arguments) or not set(
                required_arguments
            ).issubset(allowed):
                raise MCPBridgeError(f"MCP tool {remote_name} has invalid required arguments")

            local_name = f"mcp.{self.namespace}.{remote_name}"
            if local_name in existing or local_name in local_names:
                raise MCPBridgeError(f"MCP tool name collision: {local_name}")
            description = raw.get("description", remote_name)
            if not isinstance(description, str):
                raise MCPBridgeError(f"MCP tool {remote_name} description is invalid")
            spec = ToolSpec.create(
                local_name,
                "mcp-1",
                description.strip()[:2_000] or remote_name,
                required_arguments=required_arguments,
                allowed_arguments=allowed,
                risk=ToolRisk.EXTERNAL_SIDE_EFFECT,
                retry_policy=ToolRetryPolicy.NEVER,
                argument_types={
                    name: property_schema["type"]
                    for name, property_schema in properties.items()
                    if "type" in property_schema
                },
                network_access=True,
            )
            specs.append((local_name, remote_name, schema, spec))
            local_names.add(local_name)

        for local_name, remote_name, schema, spec in specs:
            registry.register(spec)
            self._remote_names[local_name] = remote_name
            self._schemas[local_name] = schema
        self._registry = registry
        return tuple(local_name for local_name, *_rest in specs)

    def execute(self, call: ToolCall, *, allow_network: bool = False) -> ToolObservation:
        """Dispatch local fallback calls or make an explicitly approved MCP call."""

        if not isinstance(allow_network, bool):
            raise MCPBridgeError("allow_network must be a boolean")
        remote_name = self._remote_names.get(call.tool_name)
        if remote_name is None:
            if self.fallback is None:
                raise MCPBridgeError(f"no MCP or fallback handler for {call.tool_name}")
            if self._registry is None:
                raise MCPBridgeError("local fallback tools must be registered before dispatch")
            try:
                spec = self._registry.get(call.tool_name)
            except ToolError as error:
                raise MCPBridgeError(f"no registered fallback tool: {call.tool_name}") from error
            if spec.network_access:
                if not allow_network:
                    return ToolObservation(False, "network access is disabled")
                return self.fallback.execute(call, allow_network=allow_network)
            return self.fallback.execute(call)
        if not allow_network:
            return ToolObservation(False, "network access is disabled")
        if not call.requires_approval or not call.approved:
            return ToolObservation(False, "explicit user approval is required for remote MCP calls")
        schema = self._schemas[call.tool_name]
        self._validate_arguments(call.arguments, schema)
        result = self.client.call_tool(
            remote_name, call.arguments, approved=True, allow_network=allow_network
        )
        if result.get("isError") is True:
            return ToolObservation(False, "remote MCP tool reported an error")
        evidence = (f"mcp:{self.namespace}:{remote_name}:response",)
        return ToolObservation(
            True,
            f"remote MCP tool {remote_name} returned a response",
            {"namespace": self.namespace, "tool": remote_name, "result": result},
            evidence,
        )

    @staticmethod
    def _valid_json_type(value: Any) -> bool:
        allowed_types = {"array", "boolean", "integer", "null", "number", "object", "string"}
        return (isinstance(value, str) and value in allowed_types) or (
            isinstance(value, list)
            and bool(value)
            and all(isinstance(item, str) and item in allowed_types for item in value)
        )

    @classmethod
    def _validate_arguments(cls, arguments: Mapping[str, Any], schema: Mapping[str, Any]) -> None:
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        if not isinstance(arguments, Mapping):
            raise MCPBridgeError("remote tool arguments must be an object")
        if not set(required).issubset(arguments):
            raise MCPBridgeError("remote tool call is missing a required argument")
        if set(arguments) - set(properties):
            raise MCPBridgeError("remote tool call contains an unknown argument")
        for name, value in arguments.items():
            expected = properties[name].get("type")
            if expected is not None and not cls._matches_type(value, expected):
                raise MCPBridgeError(f"remote tool argument has the wrong type: {name}")

    @staticmethod
    def _matches_type(value: Any, expected: str | list[str]) -> bool:
        types = (expected,) if isinstance(expected, str) else tuple(expected)
        checks = {
            "array": lambda item: isinstance(item, list),
            "boolean": lambda item: isinstance(item, bool),
            "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
            "null": lambda item: item is None,
            "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
            "object": lambda item: isinstance(item, dict),
            "string": lambda item: isinstance(item, str),
        }
        return any(checks[type_name](value) for type_name in types)


class MCPToolRouter:
    """Route registered tools across multiple MCP servers and a local executor."""

    def __init__(self, registry: ToolRegistry, *, fallback: Any | None = None) -> None:
        self.registry = registry
        self.fallback = fallback
        self._namespaces: set[str] = set()
        self._routes: dict[str, MCPToolBridge] = {}

    def register_server(
        self, client: MCPClient, *, namespace: str, allow_network: bool = False
    ) -> tuple[str, ...]:
        """Discover one server and atomically add its unique namespace to the router."""

        if not isinstance(allow_network, bool):
            raise MCPBridgeError("allow_network must be a boolean")
        if not allow_network:
            raise MCPBridgeError("network access is disabled; MCP discovery was not started")
        bridge = MCPToolBridge(client, namespace=namespace)
        if namespace in self._namespaces:
            raise MCPBridgeError(f"MCP namespace already registered: {namespace}")
        names = bridge.register_tools(self.registry, allow_network=allow_network)
        self._namespaces.add(namespace)
        self._routes.update({name: bridge for name in names})
        return names

    def execute(self, call: ToolCall, *, allow_network: bool = False) -> ToolObservation:
        if not isinstance(allow_network, bool):
            raise MCPBridgeError("allow_network must be a boolean")
        bridge = self._routes.get(call.tool_name)
        if bridge is not None:
            return bridge.execute(call, allow_network=allow_network)
        if self.fallback is None:
            raise MCPBridgeError(f"no MCP route or fallback handler for {call.tool_name}")
        try:
            spec = self.registry.get(call.tool_name)
        except ToolError as error:
            raise MCPBridgeError(f"no registered fallback tool: {call.tool_name}") from error
        if spec.network_access:
            if not allow_network:
                return ToolObservation(False, "network access is disabled")
            return self.fallback.execute(call, allow_network=allow_network)
        return self.fallback.execute(call)


__all__ = ["MCPBridgeError", "MCPToolBridge", "MCPToolRouter"]
