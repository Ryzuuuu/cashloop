"""Analytics on the Order-to-Cash ledger: process mining, finance KPIs and the
generated business requirements document."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from statistics import mean, median
from typing import Any

from app.core import ZERO, money, pct, total
from app.models import Invoice, Ledger, SalesOrder, original_invoices
from app.rules import REGISTRY

ORDER_CREATED = "Order Created"
SHIPPED = "Goods Shipped"
DELIVERED = "Delivered"
INVOICED = "Invoiced"
PAID = "Payment Received"
RETURNED = "Return Received"
CREDITED = "Credit Memo Issued"

ACTIVITIES = [ORDER_CREATED, SHIPPED, DELIVERED, INVOICED, PAID, RETURNED, CREDITED]
REGION_STAGES = (
    ("Order to ship", ORDER_CREATED, SHIPPED),
    ("Ship to invoice", SHIPPED, INVOICED),
    ("Invoice to cash", INVOICED, PAID),
)
_RANK = {a: i for i, a in enumerate(ACTIVITIES)}

# The designed process. Billing may legitimately happen before or after proof of delivery.
HAPPY_PATHS = {
    (ORDER_CREATED, SHIPPED, DELIVERED, INVOICED, PAID),
    (ORDER_CREATED, SHIPPED, INVOICED, DELIVERED, PAID),
}


@dataclass(frozen=True)
class Event:
    activity: str
    at: datetime


def order_events(order: SalesOrder) -> list[Event]:
    events = [Event(ORDER_CREATED, order.created_at)]
    for d in order.deliveries:
        events.append(Event(SHIPPED, d.shipped_at))
        if d.delivered_at:
            events.append(Event(DELIVERED, d.delivered_at))
    for inv in order.invoices:
        events.append(Event(INVOICED, inv.issued_at))
        events.extend(Event(PAID, p.received_at) for p in inv.payments)
    for r in order.returns:
        events.append(Event(RETURNED, r.created_at))
        if r.credit_memo_at:
            events.append(Event(CREDITED, r.credit_memo_at))
    events.sort(key=lambda e: (e.at, _RANK[e.activity]))
    return events


def is_completed(trace: tuple[str, ...]) -> bool:
    return PAID in trace


def is_conformant(trace: tuple[str, ...]) -> bool:
    """A completed case follows a happy path, optionally followed by a credited return."""
    core = list(trace)
    while core and core[-1] in (RETURNED, CREDITED):
        core.pop()
    returns = trace.count(RETURNED)
    if returns and trace.count(CREDITED) != returns:
        return False
    # Payments are allowed to arrive after a return was booked.
    core = [a for a in core if a not in (RETURNED, CREDITED)]
    return tuple(core) in HAPPY_PATHS


def _hours(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600


def _p90(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(0.9 * (len(ordered) - 1))))]


def mine(ledger: Ledger, top_variants: int = 8) -> dict:
    traces: dict[str, tuple[str, ...]] = {}
    durations: dict[tuple[str, str], list[float]] = defaultdict(list)
    cycle_days: dict[tuple[str, ...], list[float]] = defaultdict(list)
    region_stage: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))

    for order in ledger.orders:
        events = order_events(order)
        trace = tuple(e.activity for e in events)
        traces[order.id] = trace
        for a, b in zip(events, events[1:], strict=False):
            durations[(a.activity, b.activity)].append(_hours(a.at, b.at))
        if is_completed(trace):
            cycle_days[trace].append(_hours(events[0].at, events[-1].at) / 24)

        firsts: dict[str, datetime] = {}
        for e in events:
            firsts.setdefault(e.activity, e.at)
        region = order.customer.region
        for label, a, b in REGION_STAGES:
            if a in firsts and b in firsts:
                region_stage[region][label].append(_hours(firsts[a], firsts[b]) / 24)

    counts = Counter(traces.values())
    total = len(traces) or 1
    variants = [
        {
            "rank": i + 1,
            "path": list(trace),
            "cases": n,
            "share": round(n / total * 100, 1),
            "completed": is_completed(trace),
            "conformant": is_completed(trace) and is_conformant(trace),
            "avg_cycle_days": round(mean(cycle_days[trace]), 1) if cycle_days[trace] else None,
        }
        for i, (trace, n) in enumerate(counts.most_common(top_variants))
    ]

    edges = [
        {
            "source": a,
            "target": b,
            "cases": len(hours),
            "median_hours": round(median(hours), 1),
            "p90_hours": round(_p90(hours), 1),
        }
        for (a, b), hours in durations.items()
    ]
    edges.sort(key=lambda e: e["cases"], reverse=True)

    # Waiting for cash is governed by payment terms and returns are exceptions, so
    # the operational bottleneck is searched on the core fulfilment-to-billing flow.
    core = {ORDER_CREATED, SHIPPED, DELIVERED, INVOICED}
    significant = [
        e
        for e in edges
        if e["cases"] >= max(10, total // 50) and e["source"] in core and e["target"] in core
    ]
    bottleneck = max(significant, key=lambda e: e["p90_hours"], default=None)

    completed = [t for t in traces.values() if is_completed(t)]
    conformant = sum(1 for t in completed if is_conformant(t))

    activity_counts = Counter(a for t in traces.values() for a in t)
    # Where each activity usually sits in a trace; the UI lays the map out from this.
    positions: dict[str, list[int]] = defaultdict(list)
    for t in traces.values():
        for a in dict.fromkeys(t):
            positions[a].append(t.index(a))
    nodes = [
        {
            "id": a,
            "cases": activity_counts.get(a, 0),
            "position": round(mean(positions[a]), 2) if positions[a] else None,
        }
        for a in ACTIVITIES
    ]

    by_region = [
        {
            "region": region,
            **{label: round(median(vals), 1) for label, vals in stages.items() if vals},
        }
        for region, stages in sorted(region_stage.items())
    ]

    return {
        "regional_hotspot": _hotspot(region_stage, min_orders=max(5, total // 50)),
        "cases": len(traces),
        "completed_cases": len(completed),
        "variant_count": len(counts),
        "conformance_rate": round(conformant / len(completed) * 100, 1) if completed else 0.0,
        "variants": variants,
        "nodes": nodes,
        "edges": edges,
        "bottleneck": bottleneck,
        "region_stages": [label for label, _, _ in REGION_STAGES],
        "stage_days_by_region": by_region,
    }


def _hotspot(region_stage: dict[str, dict[str, list[float]]], min_orders: int) -> dict | None:
    """The region and stage that run slowest relative to the rest of the business.

    Regions with fewer than `min_orders` observations are skipped: one slow order
    in a tiny region is noise, not a hotspot.
    """
    best = None
    stages = {label for stages in region_stage.values() for label in stages}
    for label in sorted(stages):
        everyone = [v for stages in region_stage.values() for v in stages.get(label, [])]
        if not everyone:
            continue
        baseline = median(everyone)
        for region, stages in region_stage.items():
            vals = stages.get(label)
            if len(vals or ()) < min_orders or baseline <= 0:
                continue
            ratio = median(vals) / baseline
            if best is None or ratio > best["ratio"]:
                best = {
                    "region": region,
                    "stage": label,
                    "median_days": round(median(vals), 1),
                    "baseline_days": round(baseline, 1),
                    "ratio": round(ratio, 2),
                }
    return best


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


_IDS = {
    "Order Created": "OC",
    "Goods Shipped": "GS",
    "Delivered": "DL",
    "Invoiced": "IN",
    "Payment Received": "PR",
    "Return Received": "RR",
    "Credit Memo Issued": "CM",
}


def _days(hours: float) -> str:
    return f"{hours / 24:.1f}d" if hours >= 24 else f"{hours:.0f}h"


def process_mermaid(process: dict[str, Any], min_share: float = 0.02) -> str:
    """As-is process map as a Mermaid flowchart, labelled with volume and median time."""
    cases = max(process["cases"], 1)
    lines = ["flowchart LR"]
    kept = [e for e in process["edges"] if e["cases"] / cases >= min_share]
    shown = {e["source"] for e in kept} | {e["target"] for e in kept}
    for node in process["nodes"]:
        if node["id"] in shown:
            lines.append(f'    {_IDS[node["id"]]}["{node["id"]}<br/>{node["cases"]} cases"]')
    bottleneck = process.get("bottleneck") or {}
    styled = []
    for link, e in enumerate(kept):
        label = f"{e['cases']} · {_days(e['median_hours'])}"
        lines.append(f'    {_IDS[e["source"]]} -->|"{label}"| {_IDS[e["target"]]}')
        if e["source"] == bottleneck.get("source") and e["target"] == bottleneck.get("target"):
            styled.append(link)
    for idx in styled:
        lines.append(f"    linkStyle {idx} stroke:#ff5c35,stroke-width:3px")
    lines.append("    classDef default fill:#fbf8f2,stroke:#1f1b16,color:#1f1b16")
    return "\n".join(lines)


def _money(v: str | Decimal) -> str:
    return f"${Decimal(v):,.0f}"


def build_brd(kpis: dict[str, Any], process: dict[str, Any], summary: dict[str, Any]) -> dict:
    bottleneck = process.get("bottleneck")
    hotspot = process.get("regional_hotspot")
    top = summary["by_rule"][:3]

    md: list[str] = [
        "# Order-to-Cash Controls: Business Requirements",
        "",
        f"_Generated from live ledger data as of {kpis['as_of']}._",
        "",
        "## 1. Background",
        "",
        f"The Order-to-Cash (O2C) cycle processed **{kpis['orders']} sales orders** and billed "
        f"**{_money(kpis['billed_total'])}** in the review window. Open receivables stand at "
        f"**{_money(kpis['open_ar'])}** with a DSO of **{kpis['dso_days']} days**; "
        f"{kpis['overdue_share']}% of open receivables are past due.",
        "",
        "## 2. Problem statement",
        "",
        f"There are **{summary['open_cases']} open exceptions** with "
        f"**{_money(summary['value_at_risk'])}** at risk. The three costliest are:",
        "",
    ]
    for r in top:
        md.append(f"- **{r['rule_name']}**: {r['cases']} cases, {_money(r['impact'])}")
    md += [
        "",
        f"Only **{process['conformance_rate']}%** of completed orders followed the designed "
        f"process, across **{process['variant_count']}** distinct paths.",
        "",
        "## 3. As-is process",
        "",
        "Volumes and median waiting times between steps, mined from document timestamps. "
        "The red edge is the operational bottleneck.",
        "",
        "```mermaid",
        process_mermaid(process),
        "```",
        "",
    ]
    if bottleneck:
        md.append(
            f"- **Bottleneck:** {bottleneck['source']} → {bottleneck['target']}, median "
            f"{_days(bottleneck['median_hours'])}, slowest 10% over "
            f"{_days(bottleneck['p90_hours'])}."
        )
    if hotspot:
        md.append(
            f"- **Regional hotspot:** {hotspot['region']} takes {hotspot['median_days']} days "
            f"for *{hotspot['stage'].lower()}* against {hotspot['baseline_days']} days "
            f"company-wide ({hotspot['ratio']}x)."
        )
    md += [
        "",
        "## 4. Key performance indicators",
        "",
        "| KPI | Current | Definition |",
        "|---|---|---|",
        f"| DSO | {kpis['dso_days']} days | Open AR / billing in last 90 days × 90 |",
        f"| O2C cycle time | {kpis['avg_cycle_days']} days | Order creation to final cash |",
        f"| On-time delivery | {kpis['on_time_delivery']}% | Delivered on or before request |",
        f"| Perfect order rate | {kpis['perfect_order_rate']}% | On time, error free, paid |",
        f"| Invoice accuracy | {kpis['invoice_accuracy']}% | Invoices without billing errors |",
        "",
        "## 5. Functional requirements",
        "",
        "| ID | Stage | Requirement | Business rationale |",
        "|---|---|---|---|",
    ]
    for i, rule in enumerate(REGISTRY.values(), start=1):
        md.append(f"| FR-{i:02d} | {rule.stage} | {rule.requirement} | {rule.rationale} |")
    n = len(REGISTRY)
    md += [
        f"| FR-{n + 1:02d} | All | Every exception shall be triaged with a root cause, owner "
        "and recommended action. | Analysts start from a diagnosis, not raw data. |",
        f"| FR-{n + 2:02d} | All | Any action that moves money, blocks a customer or exceeds "
        "the approval threshold shall require human approval. | Segregation of duties. |",
        f"| FR-{n + 3:02d} | All | Every detection, triage and decision shall be written to an "
        "append-only audit trail. | Audit readiness. |",
        "",
        "## 6. Non-functional requirements",
        "",
        "- Money is stored and computed as exact decimals, never floating point.",
        "- Detection is idempotent: re-running it never duplicates cases and closes cases whose "
        "condition has cleared.",
        "- The AI assistant degrades to a deterministic playbook when the model is unavailable.",
        "",
        "## 7. Recommendations",
        "",
        "1. Switch physical-goods billing to delivery-based billing to remove over-billing at "
        "the source.",
        "2. Copy prices from the sales order into billing and block manual overrides above 0.5%.",
        "3. Add a duplicate check to the billing job and an automatic credit check at order entry.",
    ]
    if hotspot:
        md.append(
            f"4. Investigate warehouse capacity for {hotspot['region']}; it is the slowest "
            f"region at the *{hotspot['stage'].lower()}* stage."
        )
    return {"markdown": "\n".join(md), "mermaid": process_mermaid(process)}
