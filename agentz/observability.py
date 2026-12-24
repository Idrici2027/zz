"""Small structured observability primitives for AGENT Z."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import time
from typing import Any


@dataclass
class Trace:
    trace_id: str
    operation: str
    started_at: float = field(default_factory=time.monotonic)
    attributes: dict[str, Any] = field(default_factory=dict)
    status: str = "running"

    def finish(self, status: str, **attributes: Any) -> dict[str, Any]:
        self.status = status
        self.attributes.update(attributes)
        return {
            "trace_id": self.trace_id,
            "operation": self.operation,
            "status": self.status,
            "duration_ms": round((time.monotonic() - self.started_at) * 1000, 3),
            "attributes": dict(self.attributes),
        }


class TraceStore:
    """Append-only JSONL trace store; sensitive payloads must not be attributes."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, event: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    def read(self) -> tuple[dict[str, Any], ...]:
        if not self.path.exists():
            return ()
        return tuple(
            json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()
        )


__all__ = ["Trace", "TraceStore"]
