"""Bounded local document ingestion for the RAG knowledge base."""

from __future__ import annotations

from pathlib import Path
import subprocess

from .rag import KnowledgeBase, RetrievalError


class IngestionError(ValueError):
    """Raised when a document cannot be safely ingested."""


def ingest_file(
    knowledge: KnowledgeBase,
    path: str | Path,
    *,
    access_tags: tuple[str, ...] = ("public",),
    max_bytes: int = 2_000_000,
) -> tuple[str, ...]:
    """Ingest UTF-8 text or a text-extractable PDF from a controlled directory."""

    source = Path(path)
    if not source.is_file() or source.stat().st_size > max_bytes:
        raise IngestionError("document is missing or exceeds the ingestion limit")
    try:
        if source.suffix.casefold() == ".pdf":
            result = subprocess.run(
                ["pdftotext", "-layout", str(source), "-"],
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            )
            text = result.stdout
        else:
            text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError, subprocess.SubprocessError) as error:
        raise IngestionError(f"could not ingest document: {source.name}") from error
    try:
        return knowledge.add_document(source.name, text, access_tags=access_tags)
    except RetrievalError as error:
        raise IngestionError(str(error)) from error


__all__ = ["IngestionError", "ingest_file"]
