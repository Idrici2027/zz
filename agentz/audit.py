"""Durable, redacted audit events for AGENT Z tool execution."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from threading import Lock
from typing import Any, Mapping


_REDACTED = "[REDACTED]"
_SENSITIVE_NAMES = {
    "authorization",
    "body",
    "cookie",
    "content",
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
}
_SENSITIVE_SUFFIXES = ("_password", "_secret", "_token", "_api_key")


class AuditLogError(RuntimeError):
    """Raised when an audit event cannot be written safely."""


@dataclass(frozen=True)
class AuditEvent:
    """One redacted event tied to a request and optional tool step."""

    request_id: str
    event: str
    details: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "event": self.event,
            "details": _redact(self.details),
        }


class AuditLog:
    """Append-only JSONL audit log with restrictive file permissions."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, event: AuditEvent) -> None:
        if not event.request_id.strip() or not event.event.strip():
            raise AuditLogError("request_id and event are required")
        payload = json.dumps(event.to_dict(), ensure_ascii=False, sort_keys=True)
        try:
            with self._lock:
                with self.path.open("a", encoding="utf-8") as handle:
                    os.chmod(self.path, 0o600)
                    handle.write(payload + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
        except OSError as error:
            raise AuditLogError(f"could not append audit event: {error}") from error

    def read(self) -> tuple[dict[str, Any], ...]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return ()
        except OSError as error:
            raise AuditLogError(f"could not read audit log: {error}") from error
        events: list[dict[str, Any]] = []
        for line in lines:
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise AuditLogError("audit log contains invalid JSON") from error
            if not isinstance(value, dict):
                raise AuditLogError("audit log contains a non-object event")
            events.append(value)
        return tuple(events)


def _redact(value: Any, *, key: str = "") -> Any:
    normalized = key.casefold().replace("-", "_")
    if normalized in _SENSITIVE_NAMES or normalized.endswith(_SENSITIVE_SUFFIXES):
        return _REDACTED
    if isinstance(value, Mapping):
        return {
            str(item_key): _redact(item_value, key=str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item, key=key) for item in value]
    return value


__all__ = ["AuditEvent", "AuditLog", "AuditLogError"]
