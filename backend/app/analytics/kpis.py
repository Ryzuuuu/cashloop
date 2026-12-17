"""Finance and operations KPIs for the Order-to-Cash cycle."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from statistics import mean

from app.ledger import Ledger, original_invoices
from app.models import Invoice
from app.money import ZERO, money, pct, total

AGING_BUCKETS = ("Current", "1-30", "31-60", "61-90", "90+")


def aging_bucket(due: date, as_of: date) -> str:
    days = (as_of - due).days
    if days <= 0:
        return "Current"
    if days <= 30:
        return "1-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


def ar_aging(invoices: Iterable[Invoice], as_of: date) -> dict[str, Decimal]:
    buckets = {b: ZERO for b in AGING_BUCKETS}
    for inv in invoices:
        if inv.open_amount > 0:
            buckets[aging_bucket(inv.due_date, as_of)] += inv.open_amount
    return {b: money(v) for b, v in buckets.items()}


def compute_kpis(
    ledger: Ledger,
    flagged_orders: set[str] | None = None,
    billing_error_invoices: set[str] | None = None,
) -> dict:
    flagged_orders = flagged_orders or set()
    billing_error_invoices = billing_error_invoices or set()
    as_of = ledger.as_of

    invoices = [inv for o in ledger.orders for inv in original_invoices(o)]
    open_ar = total(inv.open_amount for inv in invoices)
    aging = ar_aging(invoices, as_of)
    overdue = total(v for b, v in aging.items() if b != "Current")

    window_start = as_of - timedelta(days=90)
    billed_90 = total(inv.amount for inv in invoices if inv.issued_at.date() >= window_start)
    dso = round(float(open_ar / billed_90 * 90), 1) if billed_90 else 0.0

    delivered = [o for o in ledger.orders if any(d.delivered_at for d in o.deliveries)]
    on_time = [
        o
        for o in delivered
        if max(d.delivered_at for d in o.deliveries if d.delivered_at).date() <= o.requested_date
    ]

    cycle_days: list[float] = []
    completed = []
    for o in ledger.orders:
        originals = original_invoices(o)
        if originals and all(inv.payments and inv.open_amount == 0 for inv in originals):
            last_cash = max(p.received_at for inv in originals for p in inv.payments)
            cycle_days.append((last_cash - o.created_at).total_seconds() / 86400)
            completed.append(o)
    on_time_ids = {o.id for o in on_time}
    perfect = [o for o in completed if o.id in on_time_ids and o.id not in flagged_orders]

    accurate = [inv for inv in invoices if inv.id not in billing_error_invoices]

    return {
        "as_of": as_of.isoformat(),
        "orders": len(ledger.orders),
        "billed_total": str(total(inv.amount for inv in invoices)),
        "collected_total": str(total(p.amount for inv in invoices for p in inv.payments)),
        "open_ar": str(open_ar),
        "overdue_ar": str(overdue),
        "overdue_share": pct(overdue, open_ar),
        "dso_days": dso,
        "avg_cycle_days": round(mean(cycle_days), 1) if cycle_days else None,
        "on_time_delivery": pct(len(on_time), len(delivered)),
        "perfect_order_rate": pct(len(perfect), len(completed)),
        "invoice_accuracy": pct(len(accurate), len(invoices)),
        "aging": [{"bucket": b, "amount": str(v)} for b, v in aging.items()],
    }


def monthly_trend(ledger: Ledger) -> list[dict]:
    billed: dict[str, Decimal] = defaultdict(lambda: ZERO)
    collected: dict[str, Decimal] = defaultdict(lambda: ZERO)
    orders: dict[str, int] = defaultdict(int)
    for o in ledger.orders:
        orders[o.created_at.strftime("%Y-%m")] += 1
        for inv in original_invoices(o):
            billed[inv.issued_at.strftime("%Y-%m")] += inv.amount
            for p in inv.payments:
                collected[p.received_at.strftime("%Y-%m")] += p.amount
    months = sorted(set(billed) | set(collected) | set(orders))
    return [
        {
            "month": m,
            "orders": orders.get(m, 0),
            "billed": str(money(billed.get(m, ZERO))),
            "collected": str(money(collected.get(m, ZERO))),
        }
        for m in months
    ]


def customer_exposure(ledger: Ledger) -> list[dict]:
    exposure: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for o in ledger.orders:
        for inv in original_invoices(o):
            exposure[o.customer_id] += inv.open_amount
    rows = []
    for cid, c in ledger.customers.items():
        open_ar = money(exposure.get(cid, ZERO))
        rows.append(
            {
                "customer_id": cid,
                "name": c.name,
                "region": c.region,
                "open_ar": str(open_ar),
                "credit_limit": str(c.credit_limit),
                "utilisation": pct(open_ar, c.credit_limit),
            }
        )
    rows.sort(key=lambda r: r["utilisation"], reverse=True)
    return rows
