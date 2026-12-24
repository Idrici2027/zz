"""Durable, auditable local memory primitives for AGENT Z."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import StrEnum
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable
from uuid import uuid4

from .secure_storage import EncryptedJSONStore, SecureStorageError


class MemoryError(ValueError):
    """Raised when a memory record or store operation violates its contract."""


class MemoryKind(StrEnum):
    WORKING = "working"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROCEDURAL = "procedural"
    USER_CONTEXT = "user_context"


@dataclass(frozen=True)
class MemoryRecord:
    """One typed memory item with provenance and an explicit deletion marker."""

    memory_id: str
    kind: MemoryKind
    content: str
    source: str
    confidence: float
    created_at: str
    updated_at: str
    deleted_at: str | None = None

    @classmethod
    def create(
        cls,
        kind: MemoryKind | str,
        content: str,
        source: str,
        confidence: float = 1.0,
        *,
        memory_id: str | None = None,
        timestamp: str | None = None,
    ) -> MemoryRecord:
        normalized_content = content.strip()
        normalized_source = source.strip()
        if not normalized_content:
            raise MemoryError("memory content must not be empty")
        if not normalized_source:
            raise MemoryError("memory source must not be empty")
        if not isinstance(confidence, (int, float)) or not 0.0 <= confidence <= 1.0:
            raise MemoryError("memory confidence must be between 0 and 1")
        normalized_timestamp = timestamp or _utc_now()
        if not normalized_timestamp.strip():
            raise MemoryError("memory timestamp must not be empty")
        try:
            normalized_kind = MemoryKind(kind)
        except ValueError as error:
            raise MemoryError(f"unknown memory kind: {kind}") from error
        return cls(
            memory_id or str(uuid4()),
            normalized_kind,
            normalized_content,
            normalized_source,
            float(confidence),
            normalized_timestamp,
            normalized_timestamp,
        )

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["kind"] = self.kind.value
        return data


Clock = Callable[[], str]


class PersistentMemory:
    """A small JSON-backed memory store with atomic persistence and safe defaults."""

    SCHEMA_VERSION = 1

    def __init__(
        self,
        path: str | Path,
        *,
        clock: Clock | None = None,
        encryption_key: bytes | None = None,
    ) -> None:
        self.path = Path(path)
        self._clock = clock or _utc_now
        self._records: dict[str, MemoryRecord] = {}
        self._secure_store = (
            EncryptedJSONStore(self.path, encryption_key) if encryption_key is not None else None
        )

    def add(
        self,
        kind: MemoryKind | str,
        content: str,
        source: str,
        confidence: float = 1.0,
        *,
        memory_id: str | None = None,
    ) -> MemoryRecord:
        """Add and persist a new memory record."""

        record = MemoryRecord.create(
            kind,
            content,
            source,
            confidence,
            memory_id=memory_id,
            timestamp=self._clock(),
        )
        if record.memory_id in self._records:
            raise MemoryError(f"memory already exists: {record.memory_id}")
        self._records[record.memory_id] = record
        self._save()
        return record

    def get(self, memory_id: str, *, include_deleted: bool = False) -> MemoryRecord:
        try:
            record = self._records[memory_id]
        except KeyError as error:
            raise KeyError(f"unknown memory: {memory_id}") from error
        if record.deleted_at is not None and not include_deleted:
            raise KeyError(f"memory is deleted: {memory_id}")
        return record

    def list(
        self,
        *,
        kind: MemoryKind | str | None = None,
        include_deleted: bool = False,
    ) -> tuple[MemoryRecord, ...]:
        """List records in deterministic insertion-independent order."""

        selected_kind = MemoryKind(kind) if kind is not None else None
        records = [
            record
            for record in self._records.values()
            if (selected_kind is None or record.kind == selected_kind)
            and (include_deleted or record.deleted_at is None)
        ]
        return tuple(sorted(records, key=lambda item: (item.updated_at, item.memory_id)))

    def search(
        self,
        query: str,
        *,
        kind: MemoryKind | str | None = None,
    ) -> tuple[MemoryRecord, ...]:
        """Return active records whose content or source contains the query."""

        normalized_query = query.strip().casefold()
        if not normalized_query:
            raise MemoryError("memory search query must not be empty")
        return tuple(
            record
            for record in self.list(kind=kind)
            if normalized_query in record.content.casefold()
            or normalized_query in record.source.casefold()
        )

    def delete(self, memory_id: str) -> MemoryRecord:
        """Soft-delete a record while retaining an auditable tombstone."""

        record = self.get(memory_id, include_deleted=True)
        if record.deleted_at is not None:
            return record
        deleted_at = self._clock()
        deleted = MemoryRecord(
            record.memory_id,
            record.kind,
            record.content,
            record.source,
            record.confidence,
            record.created_at,
            deleted_at,
            deleted_at,
        )
        self._records[memory_id] = deleted
        self._save()
        return deleted

    def load(self) -> None:
        """Load and validate the complete store, replacing in-memory state."""

        try:
            raw = (
                self._secure_store.load()
                if self._secure_store is not None
                else json.loads(self.path.read_text(encoding="utf-8"))
            )
            if not isinstance(raw, dict) or raw.get("schema_version") != self.SCHEMA_VERSION:
                raise MemoryError("unsupported memory store schema")
            records = raw.get("records")
            if not isinstance(records, list):
                raise MemoryError("memory records must be a list")
            restored: dict[str, MemoryRecord] = {}
            for item in records:
                record = _record_from_dict(item)
                if record.memory_id in restored:
                    raise MemoryError("duplicate memory identifier")
                restored[record.memory_id] = record
            self._records = restored
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            SecureStorageError,
            TypeError,
            ValueError,
        ) as error:
            if isinstance(error, MemoryError):
                raise
            raise MemoryError(f"could not load memory store: {self.path}") from error

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": self.SCHEMA_VERSION,
            "records": [record.to_dict() for record in self.list(include_deleted=True)],
        }
        if self._secure_store is not None:
            self._secure_store.save(payload)
            return
        serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        temporary_path: Path | None = None
        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(serialized)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, self.path)
            temporary_path = None
        except OSError as error:
            raise MemoryError(f"could not save memory store: {self.path}") from error
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink()
                except OSError:
                    pass


def _record_from_dict(raw: object) -> MemoryRecord:
    if not isinstance(raw, dict):
        raise MemoryError("memory record must be an object")
    required = {
        "memory_id",
        "kind",
        "content",
        "source",
        "confidence",
        "created_at",
        "updated_at",
        "deleted_at",
    }
    if set(raw) != required:
        raise MemoryError("memory record fields do not match schema")
    record = MemoryRecord.create(
        raw["kind"],
        raw["content"],
        raw["source"],
        raw["confidence"],
        memory_id=raw["memory_id"],
        timestamp=raw["created_at"],
    )
    if not isinstance(raw["updated_at"], str) or not raw["updated_at"].strip():
        raise MemoryError("memory updated_at must be a non-empty string")
    if raw["deleted_at"] is not None and not isinstance(raw["deleted_at"], str):
        raise MemoryError("memory deleted_at must be a string or null")
    return MemoryRecord(
        record.memory_id,
        record.kind,
        record.content,
        record.source,
        record.confidence,
        record.created_at,
        raw["updated_at"],
        raw["deleted_at"],
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
