"""Small dependency-free bilingual local language layer for AGENT Z.

This is an auditable rule-based language layer, not a neural LLM. It handles
Arabic, English, mixed text, and programming-oriented requests locally, while
preserving the typed model-decision boundary for a future Idrici LM.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from .goal_understanding import GoalIntent, GoalUnderstandingEngine, UnderstoodGoal
from .runtime import ModelDecision


@dataclass(frozen=True)
class LocalPrompt:
    text: str
    language: str
    domain: str
    understood: UnderstoodGoal
    code_blocks: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "language": self.language,
            "domain": self.domain,
            "understood": self.understood.to_dict(),
            "code_blocks": list(self.code_blocks),
        }


class BilingualCodeModel:
    """Deterministic local parser and bounded model decision provider."""

    model_name = "agent-z-rule-local-v1"
    is_local = True
    _CODE_MARKERS = (
        "python",
        "javascript",
        "typescript",
        "java",
        "kotlin",
        "أندرويد",
        "برمجة",
        "كود",
        "شيفرة",
        "دالة",
        "class ",
        "def ",
        "function ",
        "import ",
    )
    _CODE_BLOCK = re.compile(r"```(?:[\w+#.-]+)?\s*\n?(.*?)```", re.DOTALL)
    _PATH = re.compile(r"(?:^|\s)((?:[\w./-]+\.(?:py|js|ts|java|kt|txt)))\b")
    _INLINE_CONTENT = re.compile(r"\.(?:py|js|ts|java|kt|txt)\s*:\s*(.+)", re.DOTALL)
    _URL_ACTIONS = (
        "read",
        "open",
        "browse",
        "visit",
        "fetch",
        "search",
        "اقرأ",
        "اقرا",
        "افتح",
        "تصفح",
        "زر",
        "اعرض",
        "ابحث",
    )

    @staticmethod
    def has_executable_tool_decision(decision: ModelDecision) -> bool:
        """Allow the app to plan only for a concrete, named local tool call."""

        return decision.kind == "tool_call" and bool(decision.tool_name)

    def __init__(self, *, understanding: GoalUnderstandingEngine | None = None) -> None:
        self.understanding = understanding or GoalUnderstandingEngine()

    def analyze(self, text: str) -> LocalPrompt:
        understood = self.understanding.understand(text)
        lowered = understood.normalized_text.casefold()
        blocks = tuple(block.strip() for block in self._CODE_BLOCK.findall(text) if block.strip())
        domain = (
            "programming"
            if blocks or any(marker in lowered for marker in self._CODE_MARKERS)
            else "general"
        )
        return LocalPrompt(
            text,
            understood.language,
            domain,
            understood,
            blocks,
        )

    def decide(
        self,
        *,
        goal: str,
        history: tuple[Mapping[str, Any], ...],
        available_tools: tuple[str, ...],
    ) -> ModelDecision:
        """Return only a typed, bounded decision; never execute or call a network."""

        prompt = self.analyze(goal)
        if history:
            last = history[-1]
            observation = last.get("observation")
            if isinstance(observation, Mapping) and observation.get("ok"):
                evidence = tuple(str(item) for item in observation.get("evidence", ()))
                if evidence:
                    return ModelDecision("finish", evidence=evidence)
        urls = prompt.understood.entities.get("urls", ())
        if (
            "read_url" in available_tools
            and urls
            and any(action in prompt.text.casefold() for action in self._URL_ACTIONS)
        ):
            return ModelDecision(
                "tool_call",
                rationale="local bilingual rule selected the public-page reader",
                tool_name="read_url",
                arguments={"url": urls[0]},
            )
        if "write_artifact" in available_tools and self._is_write_request(prompt):
            path = self._path(prompt.text) or "result.txt"
            inline = self._INLINE_CONTENT.search(prompt.text)
            if prompt.code_blocks:
                content = prompt.code_blocks[0]
            elif inline:
                content = inline.group(1).strip()
            else:
                content = prompt.understood.objective
            return ModelDecision(
                "tool_call",
                rationale="local bilingual rule selected a registered workspace writer",
                tool_name="write_artifact",
                arguments={"path": path, "content": content},
            )
        if "read_artifact" in available_tools and self._is_read_file_request(prompt):
            path = self._path(prompt.text)
            if path:
                return ModelDecision(
                    "tool_call",
                    rationale="local bilingual rule selected a registered workspace reader",
                    tool_name="read_artifact",
                    arguments={"path": path},
                )
        if "list_workspace" in available_tools and self._is_list_request(prompt):
            return ModelDecision(
                "tool_call",
                rationale="local bilingual rule selected a registered workspace reader",
                tool_name="list_workspace",
                arguments={},
            )
        return ModelDecision(
            "fail",
            rationale="no safe registered local tool matches this request",
            evidence=(f"language={prompt.language}", f"domain={prompt.domain}"),
        )

    @staticmethod
    def _is_write_request(prompt: LocalPrompt) -> bool:
        return prompt.understood.intent in {GoalIntent.CREATE, GoalIntent.MODIFY} or any(
            word in prompt.text.casefold() for word in ("write", "create file", "اكتب", "أنشئ ملف")
        )

    @staticmethod
    def _is_list_request(prompt: LocalPrompt) -> bool:
        return prompt.understood.intent is GoalIntent.READ and any(
            word in prompt.text.casefold()
            for word in (
                "list",
                "files",
                "show workspace",
                "اعرض الملفات",
                "قائمة الملفات",
            )
        )

    @classmethod
    def _is_read_file_request(cls, prompt: LocalPrompt) -> bool:
        return (
            prompt.understood.intent is GoalIntent.READ
            and bool(cls._path(prompt.text))
            and any(
                word in prompt.text.casefold()
                for word in ("read", "open", "show", "اقرأ", "اقرا", "افتح", "اعرض")
            )
        )

    @classmethod
    def _path(cls, text: str) -> str | None:
        match = cls._PATH.search(text)
        return match.group(1) if match else None


__all__ = ["BilingualCodeModel", "LocalPrompt"]
