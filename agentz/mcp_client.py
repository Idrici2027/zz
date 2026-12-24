"""Small, dependency-free MCP Streamable HTTP client for AGENT Z.

This client targets the stateless 2026-07-28 protocol revision. It supports
public HTTPS endpoints only, bounded JSON/SSE responses, tool discovery, and
explicit per-call user approval. OAuth, stdio, and Android UI integration are
not implemented here.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


PROTOCOL_VERSION = "2026-07-28"
MAX_RESPONSE_BYTES = 1_000_000
MAX_TOOL_PAGES = 20


class MCPClientError(RuntimeError):
    """Raised when an MCP endpoint or response violates the client contract."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class MCPClient:
    """Bounded synchronous client for a manually selected remote MCP endpoint."""

    def __init__(
        self,
        endpoint: str,
        *,
        timeout_seconds: float = 15.0,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if not 1 <= max_response_bytes <= MAX_RESPONSE_BYTES:
            raise ValueError("max_response_bytes must be between 1 and 1,000,000")
        self.endpoint = self._validate_endpoint(endpoint)
        self._resolve_host = socket.getaddrinfo
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.headers = self._validate_headers(headers if headers is not None else {})
        self._request_id = 0
        self._opener = build_opener(_NoRedirect)

    @staticmethod
    def _validate_headers(headers: Mapping[str, str]) -> dict[str, str]:
        """Validate transient caller-supplied auth/custom headers without logging them."""

        if not isinstance(headers, Mapping):
            raise MCPClientError("custom headers must be a mapping of strings")
        reserved = {
            "accept",
            "content-length",
            "content-type",
            "host",
            "mcp-method",
            "mcp-name",
            "mcp-protocol-version",
        }
        token_name = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
        validated: dict[str, str] = {}
        for name, value in headers.items():
            if (
                not isinstance(name, str)
                or not isinstance(value, str)
                or not token_name.fullmatch(name)
                or not value
                or "\r" in value
                or "\n" in value
                or name.casefold() in reserved
            ):
                raise MCPClientError("custom header is invalid or overrides a protocol header")
            validated[name] = value
        return validated

    @staticmethod
    def _validate_endpoint(endpoint: str) -> str:
        parsed = urlsplit(endpoint.strip())
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
        ):
            raise MCPClientError(
                "MCP endpoint must be an HTTPS URL without credentials or fragment"
            )
        try:
            port = parsed.port
        except ValueError as error:
            raise MCPClientError("invalid MCP endpoint port") from error
        if port is not None and not 1 <= port <= 65535:
            raise MCPClientError("invalid MCP endpoint port")

        return endpoint.strip()

    def _validate_public_endpoint(self) -> None:
        parsed = urlsplit(self.endpoint)
        host = parsed.hostname.rstrip(".").lower()
        try:
            addresses = {ipaddress.ip_address(host)}
        except ValueError:
            try:
                addresses = {
                    ipaddress.ip_address(item[4][0])
                    for item in self._resolve_host(
                        host, parsed.port or 443, type=socket.SOCK_STREAM
                    )
                }
            except (OSError, ValueError) as error:
                raise MCPClientError("MCP endpoint hostname did not resolve") from error
        if not addresses or any(not address.is_global for address in addresses):
            raise MCPClientError("MCP endpoint must resolve only to public IP addresses")

    def list_tools(self, *, allow_network: bool = False) -> tuple[dict[str, Any], ...]:
        """Fetch all tool pages, rejecting malformed or duplicate definitions."""

        if not isinstance(allow_network, bool):
            raise MCPClientError("allow_network must be a boolean")
        if not allow_network:
            raise MCPClientError("network access is disabled for MCP discovery")
        collected: list[dict[str, Any]] = []
        names: set[str] = set()
        cursor: str | None = None
        for _ in range(MAX_TOOL_PAGES):
            params = {"cursor": cursor} if cursor else {}
            result = self._request("tools/list", params, allow_network=allow_network)
            if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
                raise MCPClientError("tools/list returned an invalid result")
            for tool in result["tools"]:
                if not isinstance(tool, dict):
                    raise MCPClientError("tools/list contains a malformed tool")
                name = tool.get("name")
                schema = tool.get("inputSchema")
                if not isinstance(name, str) or not name or not isinstance(schema, dict):
                    raise MCPClientError("tool must include a name and inputSchema")
                if name in names:
                    raise MCPClientError(f"duplicate MCP tool name: {name}")
                names.add(name)
                collected.append(tool)
            cursor = result.get("nextCursor")
            if cursor is None:
                return tuple(collected)
            if not isinstance(cursor, str) or not cursor:
                raise MCPClientError("tools/list returned an invalid pagination cursor")
        raise MCPClientError("tools/list exceeded the pagination limit")

    def call_tool(
        self,
        name: str,
        arguments: Mapping[str, Any],
        *,
        approved: bool = False,
        allow_network: bool = False,
    ) -> dict[str, Any]:
        """Call one remote tool only after the caller explicitly confirms it."""

        if not isinstance(allow_network, bool):
            raise MCPClientError("allow_network must be a boolean")
        if not allow_network:
            raise MCPClientError("network access is disabled for MCP calls")
        if not approved:
            raise MCPClientError("explicit user approval is required for every remote MCP call")
        if not name or not isinstance(arguments, Mapping):
            raise MCPClientError("tool name and an arguments object are required")
        result = self._request(
            "tools/call",
            {"name": name, "arguments": dict(arguments)},
            name=name,
            allow_network=allow_network,
        )
        if not isinstance(result, dict):
            raise MCPClientError("tools/call returned an invalid result")
        return result

    def _request(
        self,
        method: str,
        params: Mapping[str, Any],
        *,
        name: str | None = None,
        allow_network: bool = False,
    ) -> dict[str, Any]:
        if not isinstance(allow_network, bool):
            raise MCPClientError("allow_network must be a boolean")
        if not allow_network:
            raise MCPClientError("network access is disabled for MCP transport")
        self._validate_public_endpoint()
        self._request_id += 1
        request_id = self._request_id
        request_params = dict(params)
        request_params["_meta"] = {
            "io.modelcontextprotocol/protocolVersion": PROTOCOL_VERSION,
            "io.modelcontextprotocol/clientInfo": {"name": "AGENT-Z", "version": "0.1.0"},
            "io.modelcontextprotocol/clientCapabilities": {},
        }
        body = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
            "params": request_params,
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
            "Mcp-Method": method,
        }
        headers.update(self.headers)
        if name is not None:
            headers["Mcp-Name"] = name
        request = Request(
            self.endpoint,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with self._opener.open(request, timeout=self.timeout_seconds) as response:
                content_type = (
                    response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                )
                raw = response.read(self.max_response_bytes + 1)
        except HTTPError as error:
            raise MCPClientError(f"MCP HTTP request failed with status {error.code}") from error
        except (URLError, OSError, TimeoutError) as error:
            raise MCPClientError(
                f"MCP request failed: {error.reason if isinstance(error, URLError) else error}"
            ) from error
        if len(raw) > self.max_response_bytes:
            raise MCPClientError("MCP response exceeded the configured size limit")
        if content_type == "application/json":
            try:
                message = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise MCPClientError("MCP endpoint returned invalid JSON") from error
        elif content_type == "text/event-stream":
            message = self._last_sse_message(raw)
        else:
            raise MCPClientError("MCP endpoint returned an unsupported content type")
        if not isinstance(message, dict) or message.get("id") != request_id:
            raise MCPClientError("MCP response ID does not match the request")
        if message.get("jsonrpc") != "2.0":
            raise MCPClientError("MCP response is not JSON-RPC 2.0")
        if "error" in message:
            error = message["error"]
            detail = (
                error.get("message", "unknown protocol error")
                if isinstance(error, dict)
                else "invalid error"
            )
            raise MCPClientError(f"MCP protocol error: {detail}")
        result = message.get("result")
        if not isinstance(result, dict):
            raise MCPClientError("MCP response has no result object")
        return result

    @staticmethod
    def _last_sse_message(raw: bytes) -> dict[str, Any]:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise MCPClientError("MCP SSE response is not UTF-8") from error
        data_lines: list[str] = []
        messages: list[dict[str, Any]] = []
        for line in text.splitlines() + [""]:
            if not line:
                if data_lines:
                    try:
                        value = json.loads("\n".join(data_lines))
                    except json.JSONDecodeError as error:
                        raise MCPClientError("MCP SSE event contains invalid JSON") from error
                    if isinstance(value, dict) and "id" in value:
                        messages.append(value)
                    data_lines.clear()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if not messages:
            raise MCPClientError("MCP SSE stream contained no JSON-RPC response")
        return messages[-1]


__all__ = ["MCPClient", "MCPClientError", "PROTOCOL_VERSION"]
