"""Built-in, bounded tool adapters for the AGENT Z runtime."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .browser_policy import BrowserPolicy, BrowserPolicyError
from .runtime import ToolObservation
from .tools import (
    ToolCall,
    ToolIdempotency,
    ToolRegistry,
    ToolRetryPolicy,
    ToolRisk,
    ToolSpec,
    ToolVerificationContract,
    VerificationContractKind,
)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class BuiltinExecutor:
    """Execute only explicitly registered built-ins under a workspace root."""

    def __init__(
        self,
        workspace: str | Path,
        *,
        browser_policy: BrowserPolicy | None = None,
    ) -> None:
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.browser_policy = browser_policy or BrowserPolicy()
        self._http = build_opener(_NoRedirect)
        self.handlers: dict[str, Callable[[dict[str, Any]], ToolObservation]] = {
            "list_workspace": self._list_workspace,
            "read_artifact": self._read_artifact,
            "read_url": self._read_url,
            "write_artifact": self._write_artifact,
        }

    def register_defaults(self, registry: ToolRegistry) -> None:
        registry.register(
            ToolSpec.create(
                "list_workspace",
                "1.0",
                "List files inside the workflow workspace",
                allowed_arguments=(),
                risk=ToolRisk.LOCAL_READ,
                retry_policy=ToolRetryPolicy.SAFE,
                idempotency=ToolIdempotency.IDEMPOTENT,
                verification_contract=ToolVerificationContract.create(
                    "workspace-listing", "1.0", VerificationContractKind.WORKSPACE_LISTING
                ),
            )
        )
        registry.register(
            ToolSpec.create(
                "read_artifact",
                "1.0",
                "Read a UTF-8 artifact inside the workflow workspace",
                required_arguments=("path",),
                allowed_arguments=("path",),
                risk=ToolRisk.LOCAL_READ,
                retry_policy=ToolRetryPolicy.SAFE,
                idempotency=ToolIdempotency.IDEMPOTENT,
                verification_contract=ToolVerificationContract.create(
                    "artifact-path", "1.0", VerificationContractKind.ARTIFACT_PATH
                ),
            )
        )
        registry.register(
            ToolSpec.create(
                "read_url",
                "1.0",
                "Read a public HTTP(S) page with a bounded response size",
                required_arguments=("url",),
                allowed_arguments=("url",),
                risk=ToolRisk.LOCAL_READ,
                retry_policy=ToolRetryPolicy.SAFE,
                idempotency=ToolIdempotency.IDEMPOTENT,
                verification_contract=ToolVerificationContract.create(
                    "url-observation", "1.0", VerificationContractKind.URL
                ),
                network_access=True,
            )
        )
        registry.register(
            ToolSpec.create(
                "write_artifact",
                "1.0",
                "Write generated application artifacts inside the workflow workspace",
                required_arguments=("path", "content"),
                allowed_arguments=("path", "content"),
                risk=ToolRisk.LOCAL_WRITE,
                retry_policy=ToolRetryPolicy.SAFE,
                idempotency=ToolIdempotency.IDEMPOTENT,
                verification_contract=ToolVerificationContract.create(
                    "artifact-path", "1.0", VerificationContractKind.ARTIFACT_PATH
                ),
            )
        )

    def execute(self, call: ToolCall, *, allow_network: bool = False) -> ToolObservation:
        if not isinstance(allow_network, bool):
            return ToolObservation(False, "allow_network must be a boolean")
        if call.tool_name == "read_url" and not allow_network:
            return ToolObservation(False, "network access is disabled")
        try:
            handler = self.handlers[call.tool_name]
        except KeyError as error:
            raise ValueError(f"no handler registered for {call.tool_name}") from error
        return handler(call.arguments)

    def _list_workspace(self, _arguments: dict[str, Any]) -> ToolObservation:
        files = sorted(
            str(path.relative_to(self.workspace))
            for path in self.workspace.rglob("*")
            if path.is_file()
        )
        return ToolObservation(
            True,
            f"found {len(files)} workspace files",
            {"files": files},
            tuple(files),
        )

    def _read_url(self, arguments: dict[str, Any]) -> ToolObservation:
        url = str(arguments["url"])
        try:
            url = self.browser_policy.validate(url)
        except BrowserPolicyError as error:
            return ToolObservation(False, str(error))
        request = Request(url, headers={"User-Agent": "AGENT-Z/0.1"})
        try:
            with self._http.open(request, timeout=20) as response:
                body = response.read(256_000).decode("utf-8", errors="replace")
        except HTTPError as error:
            return ToolObservation(False, f"HTTP request failed with status {error.code}")
        return ToolObservation(
            True,
            f"read {len(body)} characters",
            {"url": url, "body": body},
            (url,),
        )

    def _read_artifact(self, arguments: dict[str, Any]) -> ToolObservation:
        target = (self.workspace / str(arguments["path"])).resolve()
        if self.workspace not in target.parents or not target.is_file():
            return ToolObservation(False, "file is outside the workspace or does not exist")
        try:
            content = target.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            return ToolObservation(False, f"could not read artifact: {error}")
        relative = str(target.relative_to(self.workspace))
        return ToolObservation(
            True,
            f"read {relative}",
            {"path": relative, "content": content},
            (relative,),
        )

    def _write_artifact(self, arguments: dict[str, Any]) -> ToolObservation:
        target = (self.workspace / str(arguments["path"])).resolve()
        if self.workspace not in target.parents and target != self.workspace:
            return ToolObservation(False, "path escapes the workflow workspace")
        target.parent.mkdir(parents=True, exist_ok=True)
        content = str(arguments["content"])
        target.write_text(content, encoding="utf-8")
        relative = str(target.relative_to(self.workspace))
        return ToolObservation(
            True,
            f"wrote {relative}",
            {"path": relative, "bytes": len(content.encode())},
            (relative,),
        )


def default_registry_and_executor(workspace: str | Path) -> tuple[ToolRegistry, BuiltinExecutor]:
    executor = BuiltinExecutor(workspace)
    registry = ToolRegistry()
    executor.register_defaults(registry)
    return registry, executor
