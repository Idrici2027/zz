"""Small deterministic evaluation harness for agent regressions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable


@dataclass(frozen=True)
class EvalCase:
    name: str
    prompt: str
    expected: tuple[str, ...]


@dataclass(frozen=True)
class EvalResult:
    name: str
    passed: bool
    missing: tuple[str, ...]
    output: str


class EvalSuite:
    """Run prompt cases against a callable and report missing expected markers."""

    def __init__(self, cases: Iterable[EvalCase]) -> None:
        self.cases = tuple(cases)
        if not self.cases or len({case.name for case in self.cases}) != len(self.cases):
            raise ValueError("eval cases must be non-empty and uniquely named")

    def run(self, runner: Callable[[str], object]) -> tuple[EvalResult, ...]:
        results = []
        for case in self.cases:
            output = str(runner(case.prompt))
            missing = tuple(marker for marker in case.expected if marker not in output)
            results.append(EvalResult(case.name, not missing, missing, output))
        return tuple(results)

    @staticmethod
    def passed(results: Iterable[EvalResult]) -> bool:
        return all(result.passed for result in results)


__all__ = ["EvalCase", "EvalResult", "EvalSuite"]
