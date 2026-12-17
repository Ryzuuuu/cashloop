"""Generate a business requirements document from what the system observes.

The as-is process map comes from process mining, the controls come from the
rule registry and the problem statement comes from the open cases. Because it
is generated, the document is never out of date with the system.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.rules import REGISTRY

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
    for node in process["nodes"]:
        if node["cases"]:
            lines.append(f'    {_IDS[node["id"]]}["{node["id"]}<br/>{node["cases"]} cases"]')
    bottleneck = process.get("bottleneck") or {}
    link = 0
    styled = []
    for e in process["edges"]:
        if e["cases"] / cases < min_share:
            continue
        label = f'{e["cases"]} · {_days(e["median_hours"])}'
        lines.append(f'    {_IDS[e["source"]]} -->|"{label}"| {_IDS[e["target"]]}')
        if e["source"] == bottleneck.get("source") and e["target"] == bottleneck.get("target"):
            styled.append(link)
        link += 1
    for idx in styled:
        lines.append(f"    linkStyle {idx} stroke:#dc2626,stroke-width:3px")
    lines.append("    classDef default fill:#f8fafc,stroke:#334155,color:#0f172a")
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
        "3. Add a duplicate check to the billing job and an automatic credit check at order "
        "entry.",
    ]
    if hotspot:
        md.append(
            f"4. Investigate warehouse capacity for {hotspot['region']}; it is the slowest "
            f"region at the *{hotspot['stage'].lower()}* stage."
        )
    return {"markdown": "\n".join(md), "mermaid": process_mermaid(process)}
