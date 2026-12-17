"""A small declarative rules engine.

Each rule is a pure function from a Ledger to Findings, registered with the
business requirement it enforces. The same registry drives detection, the API's
rule catalogue and the generated requirements document, so the documentation
can never drift from what the system actually checks.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.ledger import Ledger
from app.money import money

STAGES = ("Order", "Fulfilment", "Billing", "Collections", "Returns")
SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}


@dataclass(frozen=True)
class Finding:
    rule_code: str
    order_id: str
    customer_id: str
    document_id: str
    title: str
    detail: str
    financial_impact: Decimal
    evidence: dict[str, Any] = field(default_factory=dict)
    min_severity: str = "low"


@dataclass(frozen=True)
class Rule:
    code: str
    name: str
    stage: str
    requirement: str
    rationale: str
    check: Callable[[Ledger], Iterable[Finding]]


REGISTRY: dict[str, Rule] = {}


def rule(code: str, *, name: str, stage: str, requirement: str, rationale: str):
    """Register a rule function under a stable business code."""
    if stage not in STAGES:
        raise ValueError(f"unknown stage {stage!r}")

    def decorator(fn: Callable[[Ledger], Iterable[Finding]]):
        if code in REGISTRY:
            raise ValueError(f"duplicate rule code {code!r}")
        REGISTRY[code] = Rule(code, name, stage, requirement, rationale, fn)
        return fn

    return decorator


def severity_for(impact: Decimal, floor: str = "low") -> str:
    """Grade a finding by money at risk, never below the rule's floor."""
    if impact >= 100_000:
        grade = "critical"
    elif impact >= 20_000:
        grade = "high"
    elif impact >= 2_000:
        grade = "medium"
    else:
        grade = "low"
    return max(grade, floor, key=SEVERITY_ORDER.__getitem__)


@dataclass(frozen=True)
class GradedFinding:
    finding: Finding
    rule: Rule
    severity: str


def run_rules(ledger: Ledger, codes: Iterable[str] | None = None) -> list[GradedFinding]:
    selected = [REGISTRY[c] for c in codes] if codes else list(REGISTRY.values())
    results: list[GradedFinding] = []
    for r in selected:
        for f in r.check(ledger):
            impact = money(f.financial_impact)
            results.append(GradedFinding(f, r, severity_for(impact, f.min_severity)))
    results.sort(
        key=lambda g: (SEVERITY_ORDER[g.severity], g.finding.financial_impact), reverse=True
    )
    return results
