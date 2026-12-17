"""Process mining over the Order-to-Cash document flow.

Every sales order is a case. Its documents become timestamped events, which
gives an event log. From that log we derive the process variants (the distinct
paths orders actually take), a directly-follows graph with timings, the main
bottleneck and how well completed orders conform to the designed process.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from statistics import mean, median

from app.ledger import Ledger
from app.models import SalesOrder

ORDER_CREATED = "Order Created"
SHIPPED = "Goods Shipped"
DELIVERED = "Delivered"
INVOICED = "Invoiced"
PAID = "Payment Received"
RETURNED = "Return Received"
CREDITED = "Credit Memo Issued"

ACTIVITIES = [ORDER_CREATED, SHIPPED, DELIVERED, INVOICED, PAID, RETURNED, CREDITED]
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
        for label, a, b in (
            ("Order to ship", ORDER_CREATED, SHIPPED),
            ("Ship to invoice", SHIPPED, INVOICED),
            ("Invoice to cash", INVOICED, PAID),
        ):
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
            "mean_hours": round(mean(hours), 1),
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
    nodes = [{"id": a, "cases": activity_counts.get(a, 0)} for a in ACTIVITIES]

    by_region = [
        {
            "region": region,
            **{label: round(median(vals), 1) for label, vals in stages.items() if vals},
        }
        for region, stages in sorted(region_stage.items())
    ]

    return {
        "regional_hotspot": _hotspot(region_stage),
        "cases": len(traces),
        "completed_cases": len(completed),
        "variant_count": len(counts),
        "conformance_rate": round(conformant / len(completed) * 100, 1) if completed else 0.0,
        "variants": variants,
        "nodes": nodes,
        "edges": edges,
        "bottleneck": bottleneck,
        "stage_days_by_region": by_region,
    }


def _hotspot(region_stage: dict[str, dict[str, list[float]]]) -> dict | None:
    """The region and stage that run slowest relative to the rest of the business."""
    best = None
    stages = {label for stages in region_stage.values() for label in stages}
    for label in stages:
        everyone = [v for stages in region_stage.values() for v in stages.get(label, [])]
        if not everyone:
            continue
        baseline = median(everyone)
        for region, stages in region_stage.items():
            vals = stages.get(label)
            if not vals or baseline <= 0:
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
