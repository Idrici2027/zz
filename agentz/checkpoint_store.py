"""Atomic local persistence for AGENT Z state checkpoints."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from .secure_storage import EncryptedJSONStore, SecureStorageError
from .state_engine import Clock, StateEngine


class CheckpointStoreError(RuntimeError):
    """Raised when a local checkpoint cannot be saved or restored."""


@dataclass(frozen=True)
class ExecutionCheckpoint:
    """Minimal restart record for a bounded plan execution."""

    request_id: str
    plan_id: str
    completed_steps: tuple[str, ...]
    status: str = "in_progress"
    attempts: tuple[tuple[str, int], ...] = ()
    request_fingerprint: str | None = None
    active_step: str | None = None

    SCHEMA_VERSION = 4

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["schema_version"] = self.SCHEMA_VERSION
        data["completed_steps"] = list(self.completed_steps)
        data["attempts"] = {step_id: count for step_id, count in self.attempts}
        if self.request_fingerprint is None:
            data.pop("request_fingerprint")
        if self.active_step is None:
            data.pop("active_step")
        return data

    @classmethod
    def from_dict(cls, raw: Any) -> "ExecutionCheckpoint":
        if not isinstance(raw, dict):
            raise ValueError("execution checkpoint must be an object")
        required = {"schema_version", "request_id", "plan_id", "completed_steps", "status"}
        schema = raw.get("schema_version")
        if schema not in {1, 2, 3, cls.SCHEMA_VERSION} or set(raw) not in (
            required,
            required | {"attempts"},
            required | {"request_fingerprint"},
            required | {"attempts", "request_fingerprint"},
            required | {"active_step"},
            required | {"attempts", "active_step"},
            required | {"request_fingerprint", "active_step"},
            required | {"attempts", "request_fingerprint", "active_step"},
        ):
            raise ValueError("execution checkpoint schema mismatch")
        if not all(
            isinstance(raw[key], str) and raw[key] for key in ("request_id", "plan_id", "status")
        ):
            raise ValueError("execution checkpoint identifiers must be non-empty strings")
        steps = raw["completed_steps"]
        if not isinstance(steps, list) or any(
            not isinstance(step, str) or not step for step in steps
        ):
            raise ValueError("completed_steps must be a list of non-empty strings")
        if len(set(steps)) != len(steps):
            raise ValueError("completed_steps must not contain duplicates")
        raw_attempts = raw.get("attempts", {})
        if not isinstance(raw_attempts, dict) or any(
            not isinstance(key, str) or not key or not isinstance(value, int) or value < 0
            for key, value in raw_attempts.items()
        ):
            raise ValueError("attempts must map step ids to non-negative integers")
        attempts = tuple(sorted(raw_attempts.items()))
        fingerprint = raw.get("request_fingerprint")
        if fingerprint is not None and (not isinstance(fingerprint, str) or not fingerprint):
            raise ValueError("request_fingerprint must be a non-empty string")
        active_step = raw.get("active_step")
        if active_step is not None and (not isinstance(active_step, str) or not active_step):
            raise ValueError("active_step must be a non-empty string")
        return cls(
            raw["request_id"],
            raw["plan_id"],
            tuple(steps),
            raw["status"],
            attempts,
            fingerprint,
            active_step,
        )


class ExecutionCheckpointStore:
    """Atomically persist and validate execution restart records."""

    def __init__(self, path: str | Path, *, encryption_key: bytes | None = None) -> None:
        self.path = Path(path)
        self._secure_store = (
            EncryptedJSONStore(self.path, encryption_key) if encryption_key is not None else None
        )

    def save(self, checkpoint: ExecutionCheckpoint) -> None:
        payload = checkpoint.to_dict()
        if self._secure_store is not None:
            try:
                self._secure_store.save(payload)
            except SecureStorageError as error:
                raise CheckpointStoreError(
                    f"could not save execution checkpoint: {self.path}"
                ) from error
            return
        _atomic_json_save(self.path, payload, "execution checkpoint")

    def load(self) -> ExecutionCheckpoint:
        try:
            raw = (
                self._secure_store.load()
                if self._secure_store is not None
                else json.loads(self.path.read_text(encoding="utf-8"))
            )
            return ExecutionCheckpoint.from_dict(raw)
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            SecureStorageError,
            TypeError,
            ValueError,
        ) as error:
            raise CheckpointStoreError(
                f"could not load execution checkpoint: {self.path}"
            ) from error


class CheckpointStore:
    """Persist validated StateEngine checkpoints using an atomic file replace."""

    def __init__(self, path: str | Path, *, encryption_key: bytes | None = None) -> None:
        self.path = Path(path)
        self._secure_store = (
            EncryptedJSONStore(self.path, encryption_key) if encryption_key is not None else None
        )

    def save(self, engine: StateEngine) -> None:
        """Write a JSON checkpoint without exposing a partially written file."""

        payload = engine.checkpoint()
        if self._secure_store is not None:
            try:
                self._secure_store.save(payload)
            except SecureStorageError as error:
                raise CheckpointStoreError(f"could not save checkpoint: {self.path}") from error
            return
        _atomic_json_save(self.path, payload, "checkpoint")

    def load(self, *, clock: Clock | None = None) -> StateEngine:
        """Read and validate a checkpoint; never return partially valid state."""

        try:
            raw: Any = (
                self._secure_store.load()
                if self._secure_store is not None
                else json.loads(self.path.read_text(encoding="utf-8"))
            )
            if not isinstance(raw, dict):
                raise ValueError("checkpoint root must be an object")
            return StateEngine.from_checkpoint(raw, clock=clock)
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            SecureStorageError,
            TypeError,
            ValueError,
        ) as error:
            raise CheckpointStoreError(f"could not load checkpoint: {self.path}") from error


def _atomic_json_save(path: Path, payload: Any, label: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    temporary_path: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            os.chmod(temporary_path, 0o600)
            temporary.write(serialized)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, path)
        os.chmod(path, 0o600)
        temporary_path = None
    except (OSError, TypeError, ValueError) as error:
        raise CheckpointStoreError(f"could not save {label}: {path}") from error
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except OSError:
                pass
