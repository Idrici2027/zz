"""Small dependency-free retrieval layer for AGENT Z.

This is intentionally lexical rather than neural: documents are chunked, indexed,
and retrieved deterministically with source evidence. An embedding provider can be
added later without changing the document and citation contract.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable


class RetrievalError(ValueError):
    """Raised for invalid knowledge-base inputs."""


@dataclass(frozen=True)
class KnowledgeChunk:
    chunk_id: str
    source: str
    text: str
    access_tags: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "chunk_id": self.chunk_id,
            "source": self.source,
            "text": self.text,
            "access_tags": list(self.access_tags),
        }


@dataclass(frozen=True)
class Retrieval:
    chunk: KnowledgeChunk
    score: float

    def to_dict(self) -> dict[str, object]:
        return {"score": self.score, **self.chunk.to_dict()}


class KnowledgeBase:
    """Bounded in-memory lexical RAG index with explicit source citations."""

    def __init__(self, *, chunk_size: int = 800, overlap: int = 80) -> None:
        if chunk_size < 80 or overlap < 0 or overlap >= chunk_size:
            raise RetrievalError("chunk_size must be >= 80 and overlap must be smaller")
        self.chunk_size = chunk_size
        self.overlap = overlap
        self._chunks: dict[str, KnowledgeChunk] = {}

    def add_document(
        self, source: str, text: str, *, access_tags: Iterable[str] = ()
    ) -> tuple[str, ...]:
        source = source.strip()
        text = text.strip()
        tags = tuple(sorted({tag.strip() for tag in access_tags if tag.strip()}))
        if not source or not text:
            raise RetrievalError("source and text are required")
        created: list[str] = []
        start = 0
        index = 0
        while start < len(text):
            piece = text[start : start + self.chunk_size].strip()
            if piece:
                chunk_id = f"{source}#{index}"
                self._chunks[chunk_id] = KnowledgeChunk(chunk_id, source, piece, tags)
                created.append(chunk_id)
                index += 1
            if start + self.chunk_size >= len(text):
                break
            start += self.chunk_size - self.overlap
        return tuple(created)

    def retrieve(
        self, query: str, *, top_k: int = 3, access_tags: Iterable[str] = ()
    ) -> tuple[Retrieval, ...]:
        query_tokens = self._tokens(query)
        if not query_tokens or top_k < 1:
            return ()
        allowed = set(access_tags)
        candidates: list[Retrieval] = []
        for chunk in self._chunks.values():
            if chunk.access_tags and not set(chunk.access_tags).issubset(allowed):
                continue
            tokens = self._tokens(chunk.text)
            overlap = query_tokens & tokens
            if overlap:
                score = len(overlap) / max(len(query_tokens), 1)
                candidates.append(Retrieval(chunk, round(score, 6)))
        candidates.sort(key=lambda item: (-item.score, item.chunk.chunk_id))
        return tuple(candidates[:top_k])

    def sources(self) -> tuple[str, ...]:
        return tuple(sorted({chunk.source for chunk in self._chunks.values()}))

    @staticmethod
    def _tokens(text: str) -> set[str]:
        return {
            token.casefold()
            for token in re.findall(r"[\w\u0600-\u06ff]{2,}", text, flags=re.UNICODE)
        }


__all__ = ["KnowledgeBase", "KnowledgeChunk", "Retrieval", "RetrievalError"]
