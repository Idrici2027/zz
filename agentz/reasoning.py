"""Bounded, auditable fact reasoning for AGENT Z.

This module deliberately implements a small forward-chaining engine instead of
pretending to be general intelligence. Facts and rules are explicit, matching is
exact, inference is bounded, and every derived fact keeps its supporting trace.
No code, network request, or tool call can be produced by this engine.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


class ReasoningError(ValueError):
    """Raised when a fact/rule violates the bounded reasoning contract."""


@dataclass(frozen=True)
class Fact:
    name: str
    value: str
    source: str = "user"
    confidence: float = 1.0

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.value.strip():
            raise ReasoningError("fact name and value must be non-empty")
        if not 0.0 <= self.confidence <= 1.0:
            raise ReasoningError("fact confidence must be between 0 and 1")

    @property
    def key(self) -> tuple[str, str]:
        return self.name, self.value


@dataclass(frozen=True)
class Rule:
    rule_id: str
    premises: tuple[tuple[str, str], ...]
    conclusion: Fact

    def __post_init__(self) -> None:
        if not self.rule_id.strip() or not self.premises:
            raise ReasoningError("rule id and at least one premise are required")
        if len(set(self.premises)) != len(self.premises):
            raise ReasoningError("rule premises must be unique")


@dataclass(frozen=True)
class Derivation:
    fact: Fact
    rule_id: str | None
    supports: tuple[tuple[str, str], ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "fact": {
                "name": self.fact.name,
                "value": self.fact.value,
                "source": self.fact.source,
                "confidence": self.fact.confidence,
            },
            "rule_id": self.rule_id,
            "supports": [list(item) for item in self.supports],
        }


@dataclass(frozen=True)
class ReasoningReport:
    facts: tuple[Fact, ...]
    derivations: tuple[Derivation, ...]
    rounds: int
    stopped_by_bound: bool

    def has(self, name: str, value: str) -> bool:
        return any(fact.key == (name, value) for fact in self.facts)

    def explain(self, name: str, value: str) -> tuple[Derivation, ...]:
        return tuple(item for item in self.derivations if item.fact.key == (name, value))

    def to_dict(self) -> dict[str, object]:
        return {
            "facts": [
                {
                    "name": fact.name,
                    "value": fact.value,
                    "source": fact.source,
                    "confidence": fact.confidence,
                }
                for fact in self.facts
            ],
            "derivations": [item.to_dict() for item in self.derivations],
            "rounds": self.rounds,
            "stopped_by_bound": self.stopped_by_bound,
        }


class RuleEngine:
    """Run exact forward chaining with explicit limits and auditable output."""

    def __init__(self, *, max_rounds: int = 8, max_facts: int = 256) -> None:
        if max_rounds <= 0 or max_facts <= 0:
            raise ValueError("reasoning bounds must be positive")
        self.max_rounds = max_rounds
        self.max_facts = max_facts

    def infer(self, facts: Iterable[Fact], rules: Iterable[Rule]) -> ReasoningReport:
        known: dict[tuple[str, str], Fact] = {}
        derivations: list[Derivation] = []
        for fact in facts:
            known.setdefault(fact.key, fact)
        if len(known) > self.max_facts:
            raise ReasoningError("initial facts exceed max_facts")
        rule_list = tuple(rules)
        stopped_by_bound = False
        rounds = 0
        for rounds in range(1, self.max_rounds + 1):
            additions: list[tuple[Fact, Rule]] = []
            for rule in rule_list:
                if all(premise in known for premise in rule.premises):
                    if rule.conclusion.key not in known:
                        additions.append((rule.conclusion, rule))
            if not additions:
                break
            for conclusion, rule in additions:
                if conclusion.key in known:
                    continue
                if len(known) >= self.max_facts:
                    stopped_by_bound = True
                    break
                known[conclusion.key] = conclusion
                derivations.append(Derivation(conclusion, rule.rule_id, rule.premises))
            if stopped_by_bound:
                break
        else:
            stopped_by_bound = True
        return ReasoningReport(tuple(known.values()), tuple(derivations), rounds, stopped_by_bound)


__all__ = ["Derivation", "Fact", "ReasoningError", "ReasoningReport", "Rule", "RuleEngine"]
