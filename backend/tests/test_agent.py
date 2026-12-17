from decimal import Decimal

import pytest

from app.agent import Analysis, PlaybookReasoner, build_triage_graph
from app.rules import REGISTRY

CONTEXT = {
    "customer": {"name": "Acme", "utilisation": 40.0},
    "payer": {"avg_days_late": 2.0, "prior_cases": 0},
    "linked_rules": [],
}


def case(rule="DELIVERED_NOT_BILLED", impact="1000.00", **evidence):
    return {"rule_code": rule, "financial_impact": impact, "evidence": evidence}


class FixedReasoner:
    name = "fixed"

    def __init__(self, analysis: Analysis):
        self.analysis = analysis

    def analyze(self, case, context):
        return self.analysis


class BrokenReasoner:
    name = "broken"

    def analyze(self, case, context):
        raise TimeoutError("model unavailable")


def run(reasoner, c, ctx=CONTEXT, threshold="25000"):
    return build_triage_graph(reasoner, Decimal(threshold)).invoke({"case": c, "context": ctx})


@pytest.mark.parametrize("rule", list(REGISTRY))
def test_playbook_covers_every_rule(rule):
    result = PlaybookReasoner().analyze(case(rule), CONTEXT)
    assert result.action
    assert result.owner_team


def test_low_value_safe_action_can_auto_execute():
    state = run(PlaybookReasoner(), case("DELIVERED_NOT_BILLED", "800.00", delivery="DL-1"))
    assert state["analysis"]["action"] == "post_missing_invoice"
    assert state["decision"]["requires_approval"] is False


def test_money_moving_action_always_needs_approval():
    state = run(PlaybookReasoner(), case("RETURN_WITHOUT_CREDIT_MEMO", "50.00", **{"return": "RT"}))
    assert state["decision"]["requires_approval"] is True


def test_high_value_needs_approval_whatever_the_action():
    state = run(PlaybookReasoner(), case("DELIVERED_NOT_BILLED", "90000.00"))
    assert state["decision"]["requires_approval"] is True


def test_model_cannot_skip_the_guard_with_low_confidence():
    shaky = Analysis(
        root_cause="unsure",
        action="send_dunning_reminder",
        action_detail="remind",
        owner_team="Collections",
        prevention="-",
        customer_note="-",
        confidence=0.3,
    )
    state = run(FixedReasoner(shaky), case("OVERDUE_RECEIVABLE", "100.00"))
    assert state["decision"]["requires_approval"] is True
    assert any("confidence" in r for r in state["decision"]["approval_reasons"])


def test_reasoner_failure_falls_back_to_playbook():
    state = run(BrokenReasoner(), case("DELIVERED_NOT_BILLED", "100.00"))
    assert state["provider"].startswith("playbook (fallback")
    assert state["analysis"]["action"] == "post_missing_invoice"


def test_short_payment_from_billing_error_is_not_chased():
    ctx = {**CONTEXT, "linked_rules": ["PRICE_VARIANCE"]}
    state = run(
        PlaybookReasoner(), case("SHORT_PAYMENT", "500.00", invoiced="5000", received="4500"), ctx
    )
    assert state["analysis"]["action"] == "issue_credit_memo"
    assert "upstream" in state["analysis"]["root_cause"]
