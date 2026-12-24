"""Deterministic, local-first goal understanding for AGENT Z.

This first implementation intentionally does not pretend to be a language model.
It normalizes user text, classifies a small declared intent vocabulary, extracts
constraints/entities, and creates an explicit Goal contract for later planning.
It is designed to be replaced or enriched by an on-device model without changing
its output contract.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
import re
import unicodedata
from typing import Any

from .planning import Goal, PlanningError


class GoalUnderstandingError(ValueError):
    """Raised when input cannot be converted into a safe goal representation."""


class GoalIntent(StrEnum):
    CREATE = "create"
    READ = "read"
    SEARCH = "search"
    MODIFY = "modify"
    EXECUTE = "execute"
    COMPARE = "compare"
    PLAN = "plan"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class UnderstoodGoal:
    """Structured interpretation produced without network access or inference APIs."""

    raw_text: str
    normalized_text: str
    language: str
    intent: GoalIntent
    objective: str
    constraints: tuple[str, ...]
    success_conditions: tuple[str, ...]
    entities: dict[str, tuple[str, ...]]
    confidence: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible representation for audit logs."""

        data = asdict(self)
        data["intent"] = self.intent.value
        return data

    def to_goal(self, *, goal_id: str | None = None) -> Goal:
        """Convert the interpretation into the existing planning Goal contract."""

        try:
            return Goal.from_text(
                self.objective,
                self.success_conditions,
                goal_id=goal_id,
            )
        except PlanningError as error:
            raise GoalUnderstandingError(str(error)) from error


class GoalUnderstandingEngine:
    """Small auditable parser for the first local goal-understanding milestone."""

    MAX_INPUT_LENGTH = 4_000

    _INTENT_PATTERNS: tuple[tuple[GoalIntent, tuple[str, ...]], ...] = (
        (
            GoalIntent.CREATE,
            (
                "أنشئ",
                "انشئ",
                "اصنع",
                "ابن",
                "طوّر",
                "طور",
                "اكتب",
                "create",
                "build",
                "make",
                "write",
            ),
        ),
        (GoalIntent.COMPARE, ("قارن", "مقارنة", "compare", "versus", "vs")),
        (GoalIntent.SEARCH, ("ابحث", "أوجد", "اعثر", "تحقق من", "search", "find", "look for")),
        (
            GoalIntent.MODIFY,
            ("عدّل", "عدل", "حدّث", "حدث", "غيّر", "غير", "modify", "update", "change"),
        ),
        (
            GoalIntent.EXECUTE,
            ("نفّذ", "نفذ", "شغّل", "شغل", "أرسل", "انشر", "execute", "run", "send", "publish"),
        ),
        (
            GoalIntent.READ,
            (
                "اقرأ",
                "اعرض",
                "افتح",
                "تصفح",
                "زر",
                "اشرح",
                "حلّل",
                "حلل",
                "read",
                "open",
                "browse",
                "visit",
                "show",
                "explain",
                "analyze",
            ),
        ),
        (GoalIntent.PLAN, ("خطط", "خطّة", "خطة", "خطط لي", "plan", "design")),
    )
    _COMMAND_PREFIXES = re.compile(
        r"^(?:من فضلك\s+|يرجى\s+|please\s+|can you\s+|هل يمكنك\s+)+",
        re.IGNORECASE,
    )
    _CONDITION_MARKERS = re.compile(
        r"\s+(?:بحيث|حتى|على أن|مع شرط|يجب أن|لكي|so that|such that|must)\s+",
        re.IGNORECASE,
    )
    _CONSTRAINT_MARKERS = re.compile(
        r"(?:دون|بدون|من دون|لا تستخدم|لا تستعمل|يجب عدم|without|do not use|must not use|must avoid)\s+(.+)$",
        re.IGNORECASE,
    )
    _URL = re.compile(r"https?://[^\s،,؛;()\[\]{}<>\"']+", re.IGNORECASE)
    _PATH = re.compile(r"(?:^|[\s(])((?:/|\.\.?/)[^\s،,؛;)]+)")
    _QUOTED = re.compile(r"(?:\"([^\"]+)\"|'([^']+)'|«([^»]+)»)")
    _NUMBER = re.compile(r"(?<!\w)(?:\d+(?:[.,]\d+)?)(?!\w)")

    def understand(self, text: str) -> UnderstoodGoal:
        """Parse one user request into a conservative structured interpretation."""

        if not isinstance(text, str):
            raise GoalUnderstandingError("goal text must be a string")
        raw_text = text
        normalized = self.normalize(text)
        if not normalized:
            raise GoalUnderstandingError("goal text must not be empty")
        if len(normalized) > self.MAX_INPUT_LENGTH:
            raise GoalUnderstandingError("goal text exceeds the maximum supported length")

        language = self._detect_language(normalized)
        intent = self._classify_intent(normalized)
        objective = self._extract_objective(normalized)
        constraints = self._extract_constraints(normalized)
        conditions = self._extract_success_conditions(normalized, objective)
        entities = self._extract_entities(normalized)
        warnings: list[str] = []
        if intent is GoalIntent.UNKNOWN:
            warnings.append("intent was not matched to a declared command vocabulary")
        if not constraints:
            warnings.append("no explicit constraints were detected")
        if not self._has_explicit_condition(normalized):
            warnings.append("success condition was generated conservatively")
        confidence = self._confidence(intent, normalized, constraints)
        return UnderstoodGoal(
            raw_text=raw_text,
            normalized_text=normalized,
            language=language,
            intent=intent,
            objective=objective,
            constraints=constraints,
            success_conditions=conditions,
            entities=entities,
            confidence=confidence,
            warnings=tuple(warnings),
        )

    def understand_as_goal(self, text: str, *, goal_id: str | None = None) -> Goal:
        """Convenience method for the planner boundary."""

        return self.understand(text).to_goal(goal_id=goal_id)

    @staticmethod
    def normalize(text: str) -> str:
        """Apply conservative Unicode and whitespace normalization while preserving meaning."""

        normalized = unicodedata.normalize("NFC", text)
        normalized = normalized.replace("ـ", "")
        normalized = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", normalized)
        normalized = re.sub(r"\s+", " ", normalized).strip()
        return normalized

    def _classify_intent(self, text: str) -> GoalIntent:
        lowered = text.casefold()
        for intent, patterns in self._INTENT_PATTERNS:
            if any(pattern.casefold() in lowered for pattern in patterns):
                return intent
        return GoalIntent.UNKNOWN

    def _extract_objective(self, text: str) -> str:
        without_prefix = self._COMMAND_PREFIXES.sub("", text).strip(" .،؛;:")
        objective = self._CONDITION_MARKERS.split(without_prefix, maxsplit=1)[0]
        objective = self._CONSTRAINT_MARKERS.sub("", objective).strip(" .،؛;:")
        return objective or without_prefix

    def _extract_constraints(self, text: str) -> tuple[str, ...]:
        constraints: list[str] = []
        match = self._CONSTRAINT_MARKERS.search(text)
        if match:
            constraints.append(match.group(1).strip(" .،؛;:"))
        for marker in ("يجب أن", "must", "على أن"):
            if marker.casefold() in text.casefold():
                tail = text.casefold().split(marker.casefold(), 1)[1].strip(" .،؛;:")
                if tail and tail not in constraints:
                    constraints.append(tail)
        return tuple(dict.fromkeys(item for item in constraints if item))

    def _extract_success_conditions(self, text: str, objective: str) -> tuple[str, ...]:
        parts = self._CONDITION_MARKERS.split(text, maxsplit=1)
        if len(parts) == 2:
            condition = parts[1].strip(" .،؛;:")
            if condition:
                return (condition,)
        return (self._default_success_condition(objective),)

    @staticmethod
    def _default_success_condition(objective: str) -> str:
        return f"the requested objective is completed and its result is observable: {objective}"

    def _extract_entities(self, text: str) -> dict[str, tuple[str, ...]]:
        urls = tuple(dict.fromkeys(self._URL.findall(text)))
        paths = tuple(dict.fromkeys(match.group(1) for match in self._PATH.finditer(text)))
        quoted = tuple(
            dict.fromkeys(item for match in self._QUOTED.findall(text) for item in match if item)
        )
        numbers = tuple(dict.fromkeys(self._NUMBER.findall(text)))
        entities: dict[str, tuple[str, ...]] = {}
        if urls:
            entities["urls"] = urls
        if paths:
            entities["paths"] = paths
        if quoted:
            entities["quoted"] = quoted
        if numbers:
            entities["numbers"] = numbers
        return entities

    @staticmethod
    def _detect_language(text: str) -> str:
        arabic = sum("\u0600" <= char <= "\u06ff" for char in text)
        latin = sum(("a" <= char.casefold() <= "z") for char in text)
        if arabic and latin:
            return "mixed"
        if arabic:
            return "ar"
        if latin:
            return "en"
        return "unknown"

    def _has_explicit_condition(self, text: str) -> bool:
        return bool(self._CONDITION_MARKERS.search(text))

    def _confidence(self, intent: GoalIntent, text: str, constraints: tuple[str, ...]) -> float:
        score = 0.45
        if intent is not GoalIntent.UNKNOWN:
            score += 0.25
        if self._has_explicit_condition(text):
            score += 0.20
        if constraints:
            score += 0.05
        return min(score, 0.95)
