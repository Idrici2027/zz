"""Deterministic cache and model-routing policy primitives."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import hashlib
import time
from typing import Callable, Generic, TypeVar


T = TypeVar("T")


class Route(StrEnum):
    SMALL = "small"
    LARGE = "large"


@dataclass(frozen=True)
class RouteDecision:
    route: Route
    reason: str


class ResponseCache(Generic[T]):
    """Bounded TTL cache keyed by a normalized request and policy version."""

    def __init__(self, *, max_entries: int = 128, ttl_seconds: float = 300.0) -> None:
        if max_entries < 1 or ttl_seconds <= 0:
            raise ValueError("cache limits must be positive")
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self._items: dict[str, tuple[float, T]] = {}

    @staticmethod
    def key(text: str, *, policy_version: str = "1") -> str:
        value = f"{policy_version}:{' '.join(text.casefold().split())}"
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def get(self, key: str) -> T | None:
        item = self._items.get(key)
        if item is None:
            return None
        created, value = item
        if time.monotonic() - created >= self.ttl_seconds:
            self._items.pop(key, None)
            return None
        return value

    def put(self, key: str, value: T) -> None:
        if len(self._items) >= self.max_entries and key not in self._items:
            oldest = min(self._items, key=lambda item: self._items[item][0])
            self._items.pop(oldest, None)
        self._items[key] = (time.monotonic(), value)

    def get_or_set(self, key: str, factory: Callable[[], T]) -> T:
        cached = self.get(key)
        if cached is not None:
            return cached
        value = factory()
        self.put(key, value)
        return value


class ModelRouter:
    """Route simple local requests to a small model and complex ones upward."""

    def __init__(self, *, large_threshold: int = 400) -> None:
        if large_threshold < 1:
            raise ValueError("large_threshold must be positive")
        self.large_threshold = large_threshold

    def choose(self, text: str) -> RouteDecision:
        normalized = text.strip()
        complex_markers = ("analyze", "compare", "حلل", "قارن", "policy", "سياسة")
        if len(normalized) > self.large_threshold or any(
            marker in normalized.casefold() for marker in complex_markers
        ):
            return RouteDecision(Route.LARGE, "long or analytical request")
        return RouteDecision(Route.SMALL, "bounded request")


__all__ = ["ModelRouter", "ResponseCache", "Route", "RouteDecision"]
