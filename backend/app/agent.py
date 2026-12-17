"""Reasoners propose a root cause and next action for an exception case.

Two implementations share one contract:

* PlaybookReasoner encodes how an experienced O2C analyst works each case type.
  It is deterministic, needs no network and is always available.
* GeminiReasoner asks an LLM for the same structured answer. Its output is
  validated against the same action vocabulary; anything invalid falls back to
  the playbook, so the model can suggest but never invent an action.
"""

from __future__ import annotations

import json
import logging
from decimal import Decimal
from typing import Any, Literal, Protocol, TypedDict

from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

Action = Literal[
    "cancel_duplicate_invoice",
    "issue_credit_memo",
    "reverse_and_rebill",
    "post_missing_invoice",
    "open_dispute",
    "apply_remittance_deduction",
    "send_dunning_reminder",
    "escalate_to_collections",
    "place_credit_hold",
]

ACTION_LABELS: dict[str, str] = {
    "cancel_duplicate_invoice": "Cancel the duplicate invoice",
    "issue_credit_memo": "Issue a credit memo",
    "reverse_and_rebill": "Reverse and re-bill the invoice",
    "post_missing_invoice": "Post the missing invoice",
    "open_dispute": "Open a dispute case with the customer",
    "apply_remittance_deduction": "Accept the deduction and clear the item",
    "send_dunning_reminder": "Send a payment reminder",
    "escalate_to_collections": "Escalate to the collections team",
    "place_credit_hold": "Place new orders on credit hold",
}


# The actions that make sense for each control. A model may only pick from these;
# anything else is treated as low trust and routed to a person.
ALLOWED_ACTIONS: dict[str, set[str]] = {
    "DUPLICATE_INVOICE": {"cancel_duplicate_invoice", "issue_credit_memo"},
    "BILLED_QTY_EXCEEDS_DELIVERED": {"issue_credit_memo", "reverse_and_rebill"},
    "PRICE_VARIANCE": {"reverse_and_rebill", "issue_credit_memo"},
    "INVOICE_BEFORE_GOODS_ISSUE": {"reverse_and_rebill"},
    "DELIVERED_NOT_BILLED": {"post_missing_invoice"},
    "SHORT_PAYMENT": {"issue_credit_memo", "apply_remittance_deduction", "open_dispute"},
    "OVERDUE_RECEIVABLE": {"send_dunning_reminder", "escalate_to_collections", "open_dispute"},
    "CREDIT_LIMIT_BREACH": {"place_credit_hold", "escalate_to_collections"},
    "RETURN_WITHOUT_CREDIT_MEMO": {"issue_credit_memo"},
}

# Playbook judgement calls, kept in one place so they are easy to review.
CHRONIC_LATE_DAYS = 20  # a payer this late on average is a pattern, not an oversight
ESCALATE_OVERDUE_DAYS = 60  # past this, reminders are not enough
BUSY_CUSTOMER_CASES = 5  # this many other open cases says the account needs a review
DEDUCTION_TOLERANCE_RATIO = 0.97  # customer paid at least this share of the invoice
DEDUCTION_TOLERANCE_AMOUNT = 2_000  # and the gap is below this many dollars


class Analysis(BaseModel):
    root_cause: str = Field(description="One or two sentences on why this happened.")
    action: Action
    action_detail: str = Field(description="Concrete steps an analyst should take.")
    owner_team: Literal["Billing", "Collections", "Credit Management", "Logistics", "Pricing"]
    prevention: str = Field(description="The process or system change that stops a repeat.")
    customer_note: str = Field(description="Short, polite draft message to the customer.")
    confidence: float = Field(ge=0, le=1)


class Reasoner(Protocol):
    name: str

    def analyze(self, case: dict[str, Any], context: dict[str, Any]) -> Analysis: ...


class PlaybookReasoner:
    name = "playbook"

    def analyze(self, case: dict[str, Any], context: dict[str, Any]) -> Analysis:
        rule = case["rule_code"]
        ev = case.get("evidence", {})
        cust = context["customer"]["name"]
        linked = set(context.get("linked_rules", []))
        late = context.get("payer", {}).get("avg_days_late") or 0
        amount = float(case["financial_impact"])

        if rule == "DUPLICATE_INVOICE":
            paid = float(ev.get("duplicate_paid", 0)) > 0
            return Analysis(
                root_cause=(
                    f"{ev.get('duplicate')} repeats {ev.get('original')} line for line. "
                    "The billing run was re-triggered for an order that was already billed."
                ),
                action="issue_credit_memo" if paid else "cancel_duplicate_invoice",
                action_detail=(
                    "Customer already paid the copy: issue a credit memo and offer a refund or "
                    "credit on account."
                    if paid
                    else f"Cancel {ev.get('duplicate')} before the customer pays it and confirm "
                    f"{ev.get('original')} as the valid invoice."
                ),
                owner_team="Billing",
                prevention="Block billing when an order already has an invoice with the same "
                "lines; add a duplicate check to the billing job.",
                customer_note=f"Hello {cust}, invoice {ev.get('duplicate')} was sent in error "
                f"and duplicates {ev.get('original')}. Please disregard it; we have cancelled it.",
                confidence=0.95,
            )
        if rule == "BILLED_QTY_EXCEEDS_DELIVERED":
            return Analysis(
                root_cause=(
                    f"The warehouse shipped {ev.get('delivered_qty')} of {ev.get('sku')} but "
                    f"billing used the ordered quantity ({ev.get('billed_qty')}). Billing is "
                    "driven off the order instead of the goods issue."
                ),
                action="issue_credit_memo",
                action_detail=f"Credit the {ev.get('billed_qty', 0) - ev.get('delivered_qty', 0)}"
                " undelivered units, then either ship the backorder and bill it, or close the "
                "line.",
                owner_team="Billing",
                prevention="Switch this order type to delivery-based billing so invoices follow "
                "shipped quantities.",
                customer_note=f"Hello {cust}, invoice {ev.get('invoice')} included units of "
                f"{ev.get('sku')} that have not shipped yet. A credit memo is on its way.",
                confidence=0.9,
            )
        if rule == "PRICE_VARIANCE":
            over = float(ev.get("variance_pct", 0)) > 0
            return Analysis(
                root_cause=(
                    f"The invoice price for {ev.get('sku')} differs from the order price by "
                    f"{ev.get('variance_pct')}%. A pricing condition on the billing document "
                    "did not match the agreed contract price."
                ),
                action="reverse_and_rebill",
                action_detail="Reverse the invoice and re-bill at the order price. "
                + (
                    "The customer will likely short-pay the difference if left uncorrected."
                    if over
                    else "Recover the under-billed amount on the corrected invoice."
                ),
                owner_team="Pricing",
                prevention="Copy prices from the sales order into billing and block manual "
                "price overrides above 0.5% without approval.",
                customer_note=f"Hello {cust}, we found a pricing error on invoice "
                f"{ev.get('invoice')}. A corrected invoice at your agreed price will follow.",
                confidence=0.88,
            )
        if rule == "INVOICE_BEFORE_GOODS_ISSUE":
            return Analysis(
                root_cause="The invoice was posted before any goods left the warehouse, so "
                "revenue was recognised early.",
                action="reverse_and_rebill",
                action_detail="Reverse the invoice in the current period and re-bill once the "
                "goods issue is posted. Inform the revenue accounting team.",
                owner_team="Billing",
                prevention="Make goods issue a hard prerequisite for billing on physical goods.",
                customer_note=f"Hello {cust}, please hold invoice {ev.get('invoice')}. We will "
                "send a replacement once your order ships.",
                confidence=0.85,
            )
        if rule == "DELIVERED_NOT_BILLED":
            return Analysis(
                root_cause="The delivery was never picked up by the billing run, so shipped "
                "goods are not yet a receivable.",
                action="post_missing_invoice",
                action_detail=f"Bill delivery {ev.get('delivery')} today and review the billing "
                "due list for other stuck deliveries.",
                owner_team="Billing",
                prevention="Alert on deliveries that sit in the billing due list beyond 2 days.",
                customer_note=f"Hello {cust}, your invoice for the recent shipment was delayed. "
                "You will receive it shortly.",
                confidence=0.9,
            )
        if rule == "SHORT_PAYMENT":
            upstream = linked & {"PRICE_VARIANCE", "BILLED_QTY_EXCEEDS_DELIVERED"}
            if upstream:
                return Analysis(
                    root_cause="The customer paid what they actually ordered and received. "
                    f"The gap comes from an upstream billing error ({', '.join(sorted(upstream))}"
                    "), not from the customer.",
                    action="issue_credit_memo",
                    action_detail="Resolve the linked billing case first, then credit the "
                    "difference so the invoice clears. Do not chase the customer.",
                    owner_team="Billing",
                    prevention="Fix the upstream billing control; short payments of this kind "
                    "disappear with it.",
                    customer_note=f"Hello {cust}, thank you for your payment. We found an error "
                    "on our invoice and will send a credit memo for the difference.",
                    confidence=0.92,
                )
            ratio = float(ev.get("received", 0)) / max(float(ev.get("invoiced", 1)), 1.0)
            small = ratio >= DEDUCTION_TOLERANCE_RATIO and amount < DEDUCTION_TOLERANCE_AMOUNT
            return Analysis(
                root_cause="The customer deducted part of the invoice without a matching "
                "billing error on our side; the remittance advice should explain why.",
                action="apply_remittance_deduction" if small else "open_dispute",
                action_detail="Write off the small deduction under the tolerance policy."
                if small
                else "Request the remittance advice and open a dispute for the unpaid balance.",
                owner_team="Collections",
                prevention="Ask customers to send remittance advice with every payment.",
                customer_note=f"Hello {cust}, we received a partial payment on "
                f"{ev.get('invoice')}. Could you share the reason for the deduction?",
                confidence=0.7,
            )
        if rule == "OVERDUE_RECEIVABLE":
            chronic = late >= CHRONIC_LATE_DAYS
            days = ev.get("days_overdue", 0)
            escalate = chronic or days > ESCALATE_OVERDUE_DAYS
            return Analysis(
                root_cause=f"The invoice is {days} days past due. "
                + (
                    f"{cust} pays {late:.0f} days late on average, so this is a pattern."
                    if chronic
                    else "This customer usually pays close to terms, so it may be an oversight."
                ),
                action="escalate_to_collections" if escalate else "send_dunning_reminder",
                action_detail="Hand the account to collections and review the credit terms."
                if escalate
                else "Send a polite reminder with a copy of the invoice.",
                owner_team="Collections",
                prevention="Start automated reminders 5 days before the due date.",
                customer_note=f"Hello {cust}, invoice {ev.get('invoice')} was due on "
                f"{ev.get('due_date')}. Please let us know when we can expect payment.",
                confidence=0.85,
            )
        if rule == "CREDIT_LIMIT_BREACH":
            return Analysis(
                root_cause=f"{cust} has more open receivables than its approved credit limit, "
                "and new orders kept being released.",
                action="place_credit_hold",
                action_detail="Hold new orders until overdue items are paid, or ask credit "
                "management for a reviewed, higher limit.",
                owner_team="Credit Management",
                prevention="Run an automatic credit check at order entry and block over-limit "
                "orders.",
                customer_note=f"Hello {cust}, your account has reached its credit limit. "
                "Clearing overdue invoices will release your pending orders.",
                confidence=0.9,
            )
        if rule == "RETURN_WITHOUT_CREDIT_MEMO":
            return Analysis(
                root_cause="Goods came back but no credit memo was raised, so the customer is "
                "still being charged for them.",
                action="issue_credit_memo",
                action_detail=f"Raise the credit memo for return {ev.get('return')} and link it "
                "to the original invoice.",
                owner_team="Billing",
                prevention="Create the credit memo request automatically when the return is "
                "received.",
                customer_note=f"Hello {cust}, we have received your return {ev.get('return')}. "
                "Your credit memo is being issued.",
                confidence=0.9,
            )
        raise ValueError(f"no playbook for rule {rule!r}")


SYSTEM_PROMPT = """You are a senior Order-to-Cash business systems analyst.
Given one exception case from an ERP system and its context, explain the most
likely root cause, choose exactly one action from the allowed list, name the
owning team, propose a process or system change that prevents a repeat, and
draft a short, polite note to the customer. Be specific and use the document
numbers you are given. Never invent documents or amounts."""


class GeminiReasoner:
    name = "gemini"

    def __init__(self, api_key: str, model: str, fallback_model: str | None = None) -> None:
        from langchain_google_genai import ChatGoogleGenerativeAI

        def chat(name: str, timeout: int, retries: int, **extra: Any) -> Any:
            llm = ChatGoogleGenerativeAI(
                model=name,
                google_api_key=api_key,
                temperature=0.1,
                max_retries=retries,
                timeout=timeout,
                **extra,
            )
            return llm.with_structured_output(Analysis)

        # A fast model answers first, retried twice because Google's "high demand" errors
        # pass within seconds. A larger model with low thinking is tried next, and only if
        # both fail does the caller fall back to the playbook.
        self._models = [(model, chat(model, 15, retries=2))]
        if fallback_model:
            self._models.append(
                (fallback_model, chat(fallback_model, 25, retries=0, reasoning_effort="low"))
            )

    def analyze(self, case: dict[str, Any], context: dict[str, Any]) -> Analysis:
        payload = json.dumps({"case": case, "context": context}, default=str, indent=2)
        for i, (name, llm) in enumerate(self._models):
            try:
                result = llm.invoke([("system", SYSTEM_PROMPT), ("human", payload)])
            except Exception as exc:
                if i == len(self._models) - 1:
                    raise
                log.warning("model %s failed (%s); trying the next one", name, exc)
                continue
            if isinstance(result, dict):
                result = Analysis.model_validate(result)
            return result
        raise RuntimeError("no model configured")


def build_reasoner(api_key: str | None, model: str, fallback_model: str | None = None) -> Reasoner:
    if not api_key:
        return PlaybookReasoner()
    try:
        return GeminiReasoner(api_key, model, fallback_model)
    except ImportError:
        log.warning("langchain-google-genai is not installed; using the playbook reasoner")
        return PlaybookReasoner()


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
        if (payer.get("avg_days_late") or 0) >= CHRONIC_LATE_DAYS:
            signals.append(f"Chronic late payer ({payer['avg_days_late']:.0f} days late on avg)")
        if ctx.get("customer", {}).get("utilisation", 0) > 100:
            signals.append("Customer is over its credit limit")
        if payer.get("prior_cases", 0) >= BUSY_CUSTOMER_CASES:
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
        allowed = ALLOWED_ACTIONS.get(state["case"]["rule_code"], set())
        if analysis.action not in allowed:
            reasons.append("Proposed action is outside the playbook for this control")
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
