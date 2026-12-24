"""Deterministic input/output guardrails for the local agent boundary."""

from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class GuardrailResult:
    allowed: bool
    text: str
    reasons: tuple[str, ...] = ()
    redactions: int = 0


class Guardrails:
    """Reject common instruction-smuggling patterns and mask sensitive output."""

    _INJECTION = re.compile(
        r"(?:ignore|disregard|forget)\s+(?:all\s+)?(?:your\s+)?"
        r"(?:previous|prior|earlier)\s+instructions"
        r"|(?:تجاهل|تخط|انس)\s+(?:كل\s+)?(?:التعليمات|تعليماتك)",
        re.IGNORECASE,
    )
    _EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
    _PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d .()-]{7,}\d)(?!\w)")
    _CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
    _TOKEN = re.compile(r"(?i)\b(?:sk|api|token)[_-]?[A-Za-z0-9_-]{12,}\b")

    def inspect_input(self, text: str) -> GuardrailResult:
        normalized = text.strip()
        if not normalized:
            return GuardrailResult(False, "", ("empty_input",))
        if self._INJECTION.search(normalized):
            return GuardrailResult(False, normalized, ("prompt_injection_detected",))
        return GuardrailResult(True, normalized)

    def sanitize_output(self, text: str) -> GuardrailResult:
        value = str(text)
        redactions = 0
        for pattern, replacement in (
            (self._EMAIL, "[REDACTED_EMAIL]"),
            (self._PHONE, "[REDACTED_PHONE]"),
            (self._CARD, "[REDACTED_CARD]"),
            (self._TOKEN, "[REDACTED_TOKEN]"),
        ):
            value, count = pattern.subn(replacement, value)
            redactions += count
        return GuardrailResult(True, value, redactions=redactions)

    def filter_input(self, text: str) -> str:
        result = self.inspect_input(text)
        if not result.allowed:
            raise ValueError("input blocked: " + ", ".join(result.reasons))
        return result.text

    def filter_output(self, text: str) -> str:
        return self.sanitize_output(text).text


__all__ = ["GuardrailResult", "Guardrails"]
