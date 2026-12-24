"""Local-model boundary for AGENT Z.

This module deliberately contains no network client and no hosted-model fallback.
A future local model such as Idrici LM implements this contract inside the phone
runtime. The orchestration layer remains independent from model internals.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol

from .runtime import ModelDecision


class LocalModel(Protocol):
    """Contract implemented by an on-device language/reasoning model."""

    model_name: str
    is_local: bool

    def decide(
        self,
        *,
        goal: str,
        history: tuple[Mapping[str, Any], ...],
        available_tools: tuple[str, ...],
    ) -> ModelDecision:
        """Return one typed decision without executing any action."""
        ...


class LocalModelNotConfigured(RuntimeError):
    """Raised until a real on-device model implementation is integrated."""


def require_local_model(model: LocalModel | None) -> LocalModel:
    """Fail closed instead of silently falling back to a cloud model."""

    if model is None:
        raise LocalModelNotConfigured(
            "AGENT Z requires an on-device model implementation; no cloud fallback is allowed"
        )
    return model
