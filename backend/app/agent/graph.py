"""Triage workflow as a LangGraph state machine.

    assess_signals -> analyze -> policy_guard -> END

The reasoner (LLM or playbook) only proposes. The policy guard is plain code:
it decides whether a human must approve, and an LLM cannot talk its way past it.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agent.reasoners import ACTION_LABELS, Analysis, PlaybookReasoner, Reasoner

log = logging.getLogger(__name__)

# Actions that move money or block a customer always need a person to sign off.
SENSITIVE_ACTIONS = {
    "issue_credit_memo",
    "reverse_and_rebill",
    "apply_remittance_deduction",
    "place_credit_hold",
    "escalate_to_collections",
}
MIN_CONFIDENCE = 0.6


class TriageState(TypedDict, total=False):
    case: dict[str, Any]
    context: dict[str, Any]
    signals: list[str]
    analysis: dict[str, Any]
    provider: str
    decision: dict[str, Any]
    steps: list[str]


def build_triage_graph(reasoner: Reasoner, approval_threshold: Decimal):
    fallback = PlaybookReasoner()

    def assess_signals(state: TriageState) -> TriageState:
        ctx = state["context"]
        signals = []
        linked = ctx.get("linked_rules", [])
        if linked:
            signals.append(f"Same order also has: {', '.join(sorted(linked))}")
        payer = ctx.get("payer", {})
        if (payer.get("avg_days_late") or 0) >= 20:
            signals.append(f"Chronic late payer ({payer['avg_days_late']:.0f} days late on avg)")
        if ctx.get("customer", {}).get("utilisation", 0) > 100:
            signals.append("Customer is over its credit limit")
        if payer.get("prior_cases", 0) >= 5:
            signals.append(f"{payer['prior_cases']} other open cases for this customer")
        return {"signals": signals, "steps": ["Collected order, customer and payment context"]}

    def analyze(state: TriageState) -> TriageState:
        case, ctx = state["case"], {**state["context"], "signals": state.get("signals", [])}
        provider = reasoner.name
        try:
            analysis = reasoner.analyze(case, ctx)
        except Exception as exc:  # network, quota, schema: never block the analyst
            log.warning("reasoner %s failed (%s); falling back to playbook", reasoner.name, exc)
            analysis = fallback.analyze(case, ctx)
            provider = f"{fallback.name} (fallback from {reasoner.name})"
        return {
            "analysis": analysis.model_dump(),
            "provider": provider,
            "steps": [*state.get("steps", []), f"Root cause and action proposed by {provider}"],
        }

    def policy_guard(state: TriageState) -> TriageState:
        analysis = Analysis.model_validate(state["analysis"])
        impact = Decimal(str(state["case"]["financial_impact"]))
        reasons = []
        if impact >= approval_threshold:
            reasons.append(
                f"Value at risk ${impact:,.2f} is at or above ${approval_threshold:,.0f}"
            )
        if analysis.action in SENSITIVE_ACTIONS:
            reasons.append(f"'{ACTION_LABELS[analysis.action]}' changes money or customer status")
        if analysis.confidence < MIN_CONFIDENCE:
            reasons.append(f"Low confidence ({analysis.confidence:.0%})")
        decision = {
            "requires_approval": bool(reasons),
            "approval_reasons": reasons,
            "action_label": ACTION_LABELS[analysis.action],
            "auto_executable": not reasons,
        }
        step = (
            "Policy guard: human approval required"
            if reasons
            else "Policy guard: safe to execute automatically"
        )
        return {"decision": decision, "steps": [*state.get("steps", []), step]}

    graph = StateGraph(TriageState)
    graph.add_node("assess_signals", assess_signals)
    graph.add_node("analyze", analyze)
    graph.add_node("policy_guard", policy_guard)
    graph.set_entry_point("assess_signals")
    graph.add_edge("assess_signals", "analyze")
    graph.add_edge("analyze", "policy_guard")
    graph.add_edge("policy_guard", END)
    return graph.compile()
