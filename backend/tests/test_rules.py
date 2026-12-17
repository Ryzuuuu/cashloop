"""Tests for the control catalogue, plus property-based tests for money and aging."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from app.analytics import AGING_BUCKETS, aging_bucket, ar_aging
from app.core import money, total
from app.models import Invoice, InvoiceLine, Payment
from app.rules import REGISTRY, SEVERITY_ORDER, run_rules, severity_for


def codes(ledger):
    return {g.finding.rule_code for g in run_rules(ledger)}


def test_clean_order_raises_nothing(builder):
    ledger = builder().ship().invoice().pay().ledger()
    assert codes(ledger) == set()


def test_billing_more_than_delivered_is_flagged(builder):
    ledger = builder().ship(qty=7).invoice().pay(amount="700").ledger()
    found = {g.finding.rule_code: g.finding for g in run_rules(ledger)}
    assert "BILLED_QTY_EXCEEDS_DELIVERED" in found
    assert found["BILLED_QTY_EXCEEDS_DELIVERED"].financial_impact == Decimal("300")
    assert "SHORT_PAYMENT" in found


def test_price_within_tolerance_is_ignored(builder):
    ledger = builder().ship().invoice(price="100.40").pay().ledger()
    assert "PRICE_VARIANCE" not in codes(ledger)


def test_price_outside_tolerance_is_flagged(builder):
    ledger = builder().ship().invoice(price="112").pay().ledger()
    [finding] = [g.finding for g in run_rules(ledger) if g.rule.code == "PRICE_VARIANCE"]
    assert finding.financial_impact == Decimal("120")
    assert finding.evidence["variance_pct"] == 12.0


def test_duplicate_invoice_is_flagged_once_and_graded_high(builder):
    b = builder().ship().invoice("INV-1").pay().invoice("INV-2", days=5)
    dupes = [g for g in run_rules(b.ledger()) if g.rule.code == "DUPLICATE_INVOICE"]
    assert len(dupes) == 1
    assert dupes[0].finding.document_id == "INV-2"
    assert dupes[0].severity == "high"


def test_duplicate_is_not_counted_as_overdue(builder):
    b = builder(days_ago=120).ship().invoice("INV-1").pay().invoice("INV-2", days=5)
    assert "OVERDUE_RECEIVABLE" not in codes(b.ledger())


def test_invoice_before_shipment_is_flagged(builder):
    ledger = builder().invoice(days=0).ship(days=3).pay().ledger()
    assert "INVOICE_BEFORE_GOODS_ISSUE" in codes(ledger)


def test_same_day_billing_after_shipment_is_fine(builder):
    ledger = builder().ship(days=2).invoice(days=2).pay().ledger()
    assert "INVOICE_BEFORE_GOODS_ISSUE" not in codes(ledger)


def test_unbilled_shipment_respects_grace_period(builder):
    assert "DELIVERED_NOT_BILLED" not in codes(builder(days_ago=5).ship(days=1).ledger())
    assert "DELIVERED_NOT_BILLED" in codes(builder(days_ago=30).ship(days=1).ledger())


def test_overdue_only_after_alert_window(builder):
    # invoiced 3 days after creation, 30-day terms
    assert "OVERDUE_RECEIVABLE" not in codes(builder(days_ago=60).ship().invoice().ledger())
    assert "OVERDUE_RECEIVABLE" in codes(builder(days_ago=90).ship().invoice().ledger())


def test_credit_limit_breach(builder):
    ledger = builder(limit="500").ship().invoice().ledger()
    [g] = [g for g in run_rules(ledger) if g.rule.code == "CREDIT_LIMIT_BREACH"]
    assert g.finding.financial_impact == Decimal("500")


def test_return_without_credit_memo(builder):
    credited = builder().ship().invoice().pay().return_goods(credited=True).ledger()
    missing = builder().ship().invoice().pay().return_goods(credited=False).ledger()
    assert "RETURN_WITHOUT_CREDIT_MEMO" not in codes(credited)
    assert "RETURN_WITHOUT_CREDIT_MEMO" in codes(missing)


def test_every_rule_fires_on_the_demo_ledger(demo_ledger):
    assert codes(demo_ledger) == set(REGISTRY)


def test_severity_respects_floor():
    assert severity_for(Decimal("10"), "high") == "high"
    assert severity_for(Decimal("300000"), "low") == "critical"


def test_results_are_sorted_most_severe_first(demo_ledger):
    order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    ranks = [order[g.severity] for g in run_rules(demo_ledger)]
    assert ranks == sorted(ranks, reverse=True)


# Property-based invariants

AS_OF = date(2026, 12, 17)
amounts = st.decimals(min_value=0, max_value=10_000_000, places=2, allow_nan=False)


@st.composite
def invoices(draw):
    qty = draw(st.integers(min_value=1, max_value=50))
    price = draw(st.decimals(min_value=1, max_value=50_000, places=2))
    due_offset = draw(st.integers(min_value=-200, max_value=60))
    inv = Invoice(
        id="INV",
        issued_at=datetime(2026, 1, 1),
        due_date=AS_OF + timedelta(days=due_offset),
    )
    inv.lines.append(InvoiceLine(sku="X", qty=qty, unit_price=price))
    paid_share = draw(st.sampled_from([0, 0, 25, 50, 100]))
    if paid_share:
        inv.payments.append(
            Payment(
                id="P",
                received_at=datetime(2026, 2, 1),
                amount=money(inv.amount * paid_share / 100),
                method="Wire",
            )
        )
    return inv


@given(st.lists(invoices(), max_size=40))
def test_aging_buckets_always_sum_to_open_receivables(invs):
    buckets = ar_aging(invs, AS_OF)
    assert set(buckets) == set(AGING_BUCKETS)
    assert total(buckets.values()) == total(i.open_amount for i in invs)
    assert all(v >= 0 for v in buckets.values())


@given(st.integers(min_value=-1000, max_value=1000))
def test_every_due_date_lands_in_exactly_one_bucket(offset):
    assert aging_bucket(AS_OF + timedelta(days=offset), AS_OF) in AGING_BUCKETS


@given(amounts)
def test_money_is_idempotent(value):
    assert money(money(value)) == money(value)
    assert money(value).as_tuple().exponent == -2


@given(amounts, amounts)
def test_severity_never_drops_as_impact_grows(a, b):
    lo, hi = sorted((a, b))
    assert SEVERITY_ORDER[severity_for(lo)] <= SEVERITY_ORDER[severity_for(hi)]


@given(st.lists(amounts, max_size=30))
def test_total_matches_exact_decimal_sum(values):
    assert total(values) == money(sum(values, Decimal("0")))
