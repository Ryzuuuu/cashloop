"""A small declarative rules engine.

Each rule is a pure function from a Ledger to Findings, registered with the
business requirement it enforces. The same registry drives detection, the API's
rule catalogue and the generated requirements document, so the documentation
can never drift from what the system actually checks.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.core import ZERO, money
from app.models import Invoice, Ledger, SalesOrder, invoice_signature, original_invoices

STAGES = ("Order", "Fulfilment", "Billing", "Collections", "Returns")
SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
SEVERITIES = tuple(sorted(SEVERITY_ORDER, key=SEVERITY_ORDER.__getitem__, reverse=True))
# Money at risk from which a finding reaches each grade; below the last band it is "low".
SEVERITY_BANDS = (
    ("critical", Decimal(250_000)),
    ("high", Decimal(50_000)),
    ("medium", Decimal(5_000)),
)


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
    grade = next((name for name, floor_value in SEVERITY_BANDS if impact >= floor_value), "low")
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


PRICE_TOLERANCE = Decimal("0.005")  # 0.5% rounding allowance
PAYMENT_TOLERANCE = Decimal("1.00")
UNBILLED_GRACE_DAYS = 5
OVERDUE_ALERT_DAYS = 30
CREDIT_MEMO_SLA_DAYS = 7


def _fmt(amount: Decimal) -> str:
    return f"${money(amount):,.2f}"


@rule(
    "BILLED_QTY_EXCEEDS_DELIVERED",
    name="Billed quantity exceeds delivered quantity",
    stage="Billing",
    requirement="The system shall flag any invoice line whose billed quantity is greater "
    "than the quantity delivered for the same order and SKU (three-way match).",
    rationale="Over-billing triggers disputes, short payments and revenue reversals.",
)
def billed_qty_exceeds_delivered(ledger: Ledger) -> Iterator[Finding]:
    for order in ledger.orders:
        if not order.invoices:
            continue
        delivered: Counter[str] = Counter()
        for d in order.deliveries:
            for dl in d.lines:
                delivered[dl.sku] += dl.qty
        for inv in original_invoices(order):
            for line in inv.lines:
                excess = line.qty - delivered.get(line.sku, 0)
                if excess > 0:
                    impact = line.unit_price * excess
                    yield Finding(
                        rule_code="BILLED_QTY_EXCEEDS_DELIVERED",
                        order_id=order.id,
                        customer_id=order.customer_id,
                        document_id=f"{inv.id}/{line.sku}",
                        title=f"{inv.id} bills {excess} more {line.sku} than were delivered",
                        detail=(
                            f"Billed {line.qty} units of {line.sku} but only "
                            f"{delivered.get(line.sku, 0)} were delivered. "
                            f"{_fmt(impact)} is billed for goods the customer never received."
                        ),
                        financial_impact=impact,
                        evidence={
                            "invoice": inv.id,
                            "sku": line.sku,
                            "billed_qty": line.qty,
                            "delivered_qty": delivered.get(line.sku, 0),
                            "unit_price": str(line.unit_price),
                        },
                    )


@rule(
    "PRICE_VARIANCE",
    name="Invoice price differs from order price",
    stage="Billing",
    requirement="The system shall flag any invoice line whose unit price differs from the "
    "agreed sales order price by more than 0.5%.",
    rationale="Pricing errors are the most common cause of invoice disputes and delay cash.",
)
def price_variance(ledger: Ledger) -> Iterator[Finding]:
    for order in ledger.orders:
        agreed = {line.sku: line.unit_price for line in order.lines}
        for inv in original_invoices(order):
            for line in inv.lines:
                po_price = agreed.get(line.sku)
                if po_price is None or po_price == 0:
                    continue
                variance = (line.unit_price - po_price) / po_price
                if abs(variance) > PRICE_TOLERANCE:
                    impact = abs(line.unit_price - po_price) * line.qty
                    direction = "over" if variance > 0 else "under"
                    yield Finding(
                        rule_code="PRICE_VARIANCE",
                        order_id=order.id,
                        customer_id=order.customer_id,
                        document_id=f"{inv.id}/{line.sku}",
                        title=f"{inv.id} {direction}-bills {line.sku} by {abs(variance):.1%}",
                        detail=(
                            f"Order price {_fmt(po_price)}, billed {_fmt(line.unit_price)} "
                            f"for {line.qty} units. Variance {_fmt(impact)}."
                        ),
                        financial_impact=impact,
                        evidence={
                            "invoice": inv.id,
                            "sku": line.sku,
                            "order_price": str(po_price),
                            "billed_price": str(line.unit_price),
                            "qty": line.qty,
                            "variance_pct": round(float(variance) * 100, 2),
                        },
                    )


@rule(
    "DUPLICATE_INVOICE",
    name="Duplicate invoice",
    stage="Billing",
    requirement="The system shall flag a second invoice on the same sales order whose "
    "lines, quantities and prices are identical to an earlier invoice.",
    rationale="Duplicate billing damages customer trust and overstates receivables.",
)
def duplicate_invoice(ledger: Ledger) -> Iterator[Finding]:
    for order in ledger.orders:
        first_by_sig: dict[tuple, Invoice] = {}
        for inv in order.invoices:
            sig = invoice_signature(inv)
            original = first_by_sig.get(sig)
            if original is None:
                first_by_sig[sig] = inv
                continue
            yield Finding(
                rule_code="DUPLICATE_INVOICE",
                order_id=order.id,
                customer_id=order.customer_id,
                document_id=inv.id,
                title=f"{inv.id} duplicates {original.id}",
                detail=(
                    f"{inv.id} was posted {(inv.issued_at - original.issued_at).days} day(s) "
                    f"after {original.id} with identical lines worth {_fmt(inv.amount)}."
                ),
                financial_impact=inv.amount,
                evidence={
                    "duplicate": inv.id,
                    "original": original.id,
                    "amount": str(inv.amount),
                    "duplicate_paid": str(inv.paid),
                },
                min_severity="high",
            )


@rule(
    "INVOICE_BEFORE_GOODS_ISSUE",
    name="Invoice issued before goods were shipped",
    stage="Billing",
    requirement="The system shall flag any invoice dated before the first goods issue "
    "(shipment) for its order.",
    rationale="Billing ahead of shipment recognises revenue early, an audit finding.",
)
def invoice_before_goods_issue(ledger: Ledger) -> Iterator[Finding]:
    for order in ledger.orders:
        if not order.invoices:
            continue
        shipped = min((d.shipped_at for d in order.deliveries), default=None)
        for inv in original_invoices(order):
            if shipped is None or inv.issued_at.date() < shipped.date():
                gap = (shipped - inv.issued_at).days if shipped else None
                yield Finding(
                    rule_code="INVOICE_BEFORE_GOODS_ISSUE",
                    order_id=order.id,
                    customer_id=order.customer_id,
                    document_id=inv.id,
                    title=f"{inv.id} was billed before anything shipped",
                    detail=(
                        f"Invoice dated {inv.issued_at:%d %b %Y}; "
                        + (
                            f"first shipment {shipped:%d %b %Y} ({gap} day(s) later)."
                            if shipped
                            else "no shipment recorded yet."
                        )
                    ),
                    financial_impact=inv.amount,
                    evidence={
                        "invoice": inv.id,
                        "invoiced_at": inv.issued_at.isoformat(),
                        "first_shipment": shipped.isoformat() if shipped else None,
                    },
                    min_severity="medium",
                )


@rule(
    "DELIVERED_NOT_BILLED",
    name="Shipped but not billed",
    stage="Billing",
    requirement=f"The system shall flag any order shipped more than {UNBILLED_GRACE_DAYS} "
    "days ago that has no invoice.",
    rationale="Unbilled shipments are revenue leakage and push out cash collection.",
)
def delivered_not_billed(ledger: Ledger) -> Iterator[Finding]:
    for order in ledger.orders:
        if order.invoices or not order.deliveries:
            continue
        shipped = min(d.shipped_at for d in order.deliveries)
        age = (ledger.as_of - shipped.date()).days
        if age <= UNBILLED_GRACE_DAYS:
            continue
        price = {line.sku: line.unit_price for line in order.lines}
        value = sum(
            (price.get(dl.sku, ZERO) * dl.qty for d in order.deliveries for dl in d.lines), ZERO
        )
        yield Finding(
            rule_code="DELIVERED_NOT_BILLED",
            order_id=order.id,
            customer_id=order.customer_id,
            document_id=order.deliveries[0].id,
            title=f"{order.id} shipped {age} days ago and was never billed",
            detail=f"{_fmt(value)} of goods left the warehouse with no billing document.",
            financial_impact=value,
            evidence={"delivery": order.deliveries[0].id, "days_unbilled": age},
            min_severity="medium",
        )


@rule(
    "SHORT_PAYMENT",
    name="Customer short-paid an invoice",
    stage="Collections",
    requirement="The system shall flag any invoice where cash received is less than the "
    "invoiced amount by more than $1.00 after the customer has paid.",
    rationale="Short payments usually point to a billing error upstream, not a bad payer.",
)
def short_payment(ledger: Ledger) -> Iterator[Finding]:
    for order in ledger.orders:
        for inv in original_invoices(order):
            if not inv.payments:
                continue
            gap = inv.amount - inv.paid
            if gap > PAYMENT_TOLERANCE:
                yield Finding(
                    rule_code="SHORT_PAYMENT",
                    order_id=order.id,
                    customer_id=order.customer_id,
                    document_id=inv.id,
                    title=f"{inv.id} short-paid by {_fmt(gap)}",
                    detail=(
                        f"Invoiced {_fmt(inv.amount)}, received {_fmt(inv.paid)} "
                        f"({inv.paid / inv.amount:.1%})."
                    ),
                    financial_impact=gap,
                    evidence={
                        "invoice": inv.id,
                        "invoiced": str(inv.amount),
                        "received": str(inv.paid),
                    },
                )


@rule(
    "OVERDUE_RECEIVABLE",
    name="Receivable overdue",
    stage="Collections",
    requirement=f"The system shall flag any unpaid invoice more than {OVERDUE_ALERT_DAYS} days "
    "past its due date.",
    rationale="Aged receivables raise DSO and the risk of write-off.",
)
def overdue_receivable(ledger: Ledger) -> Iterator[Finding]:
    for order in ledger.orders:
        for inv in original_invoices(order):
            if inv.payments:
                continue
            days = (ledger.as_of - inv.due_date).days
            if days > OVERDUE_ALERT_DAYS:
                yield Finding(
                    rule_code="OVERDUE_RECEIVABLE",
                    order_id=order.id,
                    customer_id=order.customer_id,
                    document_id=inv.id,
                    title=f"{inv.id} is {days} days overdue",
                    detail=f"{_fmt(inv.open_amount)} was due on {inv.due_date:%d %b %Y}.",
                    financial_impact=inv.open_amount,
                    evidence={
                        "invoice": inv.id,
                        "due_date": inv.due_date.isoformat(),
                        "days_overdue": days,
                    },
                    min_severity="high" if days > 60 else "medium",
                )


@rule(
    "CREDIT_LIMIT_BREACH",
    name="Customer exposure above credit limit",
    stage="Order",
    requirement="The system shall flag any customer whose open receivables exceed their "
    "approved credit limit.",
    rationale="Shipping more to an over-limit customer increases bad-debt exposure.",
)
def credit_limit_breach(ledger: Ledger) -> Iterator[Finding]:
    exposure: dict[str, Decimal] = defaultdict(lambda: ZERO)
    latest: dict[str, SalesOrder] = {}
    for order in ledger.orders:
        latest[order.customer_id] = order
        for inv in original_invoices(order):
            exposure[order.customer_id] += inv.open_amount
    for cid, open_ar in exposure.items():
        customer = ledger.customers[cid]
        if open_ar > customer.credit_limit:
            excess = open_ar - customer.credit_limit
            yield Finding(
                rule_code="CREDIT_LIMIT_BREACH",
                order_id=latest[cid].id,
                customer_id=cid,
                document_id=cid,
                title=f"{customer.name} is {_fmt(excess)} over its credit limit",
                detail=(
                    f"Open receivables {_fmt(open_ar)} against a limit of "
                    f"{_fmt(customer.credit_limit)} "
                    f"({open_ar / customer.credit_limit:.0%} utilised)."
                ),
                financial_impact=excess,
                evidence={
                    "open_ar": str(money(open_ar)),
                    "credit_limit": str(customer.credit_limit),
                    "latest_order": latest[cid].id,
                },
                min_severity="high",
            )


@rule(
    "RETURN_WITHOUT_CREDIT_MEMO",
    name="Return without credit memo",
    stage="Returns",
    requirement=f"The system shall flag any return older than {CREDIT_MEMO_SLA_DAYS} days "
    "that has no credit memo.",
    rationale="Customers will deduct un-credited returns from future payments.",
)
def return_without_credit_memo(ledger: Ledger) -> Iterator[Finding]:
    for order in ledger.orders:
        price = {line.sku: line.unit_price for line in order.lines}
        for ret in order.returns:
            age = (ledger.as_of - ret.created_at.date()).days
            if ret.credit_memo_amount is None and age > CREDIT_MEMO_SLA_DAYS:
                value = price.get(ret.sku, ZERO) * ret.qty
                yield Finding(
                    rule_code="RETURN_WITHOUT_CREDIT_MEMO",
                    order_id=order.id,
                    customer_id=order.customer_id,
                    document_id=ret.id,
                    title=f"{ret.id} has waited {age} days for a credit memo",
                    detail=(
                        f"{ret.qty} x {ret.sku} returned ({ret.reason}). "
                        f"{_fmt(value)} credit is owed to the customer."
                    ),
                    financial_impact=value,
                    evidence={"return": ret.id, "reason": ret.reason, "days_open": age},
                    min_severity="medium",
                )
