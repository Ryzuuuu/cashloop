"""Application services: the workflows the API exposes."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from statistics import mean
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.agent import Reasoner, build_triage_graph
from app.analytics import order_events
from app.core import ZERO, money, pct
from app.models import AuditEvent, ExceptionCase, Ledger, SalesOrder, load_ledger, original_invoices
from app.rules import REGISTRY, run_rules
from app.seed import generate_dataset, load_dataset

OPEN_STATUSES = ("open", "triaged")
CLOSED_STATUSES = ["resolved", "dismissed", "auto_closed"]
BILLING_ERROR_RULES = {"BILLED_QTY_EXCEEDS_DELIVERED", "PRICE_VARIANCE", "DUPLICATE_INVOICE"}
SYSTEM = "cashloop-detector"


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


@dataclass
class SyncResult:
    created: int
    updated: int
    auto_closed: int
    open_total: int


def humanize_status(status: str) -> str:
    return status.replace("_", " ")


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def seed_if_empty(session: Session, seed: int, order_count: int, as_of: date) -> bool:
    if session.scalar(select(func.count()).select_from(SalesOrder)):
        return False
    load_dataset(session, generate_dataset(seed, order_count, as_of))
    session.commit()
    return True


def sync_cases(session: Session, ledger: Ledger) -> SyncResult:
    """Make the case list match what the rules see in the ledger right now.

    New findings open cases, existing open cases get fresh evidence, and open
    cases whose condition no longer holds are closed by the system with an
    audit entry. Cases a person already resolved are never reopened.
    """
    findings = run_rules(ledger)
    existing = {(c.rule_code, c.document_id): c for c in session.scalars(select(ExceptionCase))}
    seen: set[tuple[str, str]] = set()
    created = updated = closed = 0
    now = _now()

    for g in findings:
        f = g.finding
        key = (f.rule_code, f.document_id)
        seen.add(key)
        case = existing.get(key)
        if case is None:
            case = ExceptionCase(
                rule_code=f.rule_code,
                stage=g.rule.stage,
                severity=g.severity,
                order_id=f.order_id,
                customer_id=f.customer_id,
                document_id=f.document_id,
                title=f.title,
                detail=f.detail,
                evidence=f.evidence,
                financial_impact=money(f.financial_impact),
                status="open",
                detected_at=now,
            )
            session.add(case)
            case.audit.append(
                AuditEvent(actor=SYSTEM, action="detected", at=now, payload={"rule": f.rule_code})
            )
            created += 1
        elif case.status in OPEN_STATUSES:
            fresh = (g.severity, f.title, f.detail, f.evidence, money(f.financial_impact))
            current = (case.severity, case.title, case.detail, case.evidence, case.financial_impact)
            if fresh != current:
                case.severity, case.title, case.detail, case.evidence = fresh[:4]
                case.financial_impact = fresh[4]
                updated += 1

    for key, case in existing.items():
        if key not in seen and case.status in OPEN_STATUSES:
            case.status = "auto_closed"
            case.resolved_at = now
            case.resolution_note = "Condition no longer present in the ledger."
            case.audit.append(AuditEvent(actor=SYSTEM, action="auto_closed", at=now, payload={}))
            closed += 1

    session.commit()
    open_total = session.scalar(select(func.count()).where(ExceptionCase.status.in_(OPEN_STATUSES)))
    return SyncResult(created, updated, closed, open_total or 0)


def flagged_sets(session: Session) -> tuple[set[str], set[str]]:
    """Orders with any open case, and invoices with an open billing-accuracy case."""
    rows = session.execute(
        select(ExceptionCase.order_id, ExceptionCase.rule_code, ExceptionCase.document_id).where(
            ExceptionCase.status.in_(OPEN_STATUSES)
        )
    )
    orders, invoices = set(), set()
    for order_id, rule_code, doc in rows:
        orders.add(order_id)
        if rule_code in BILLING_ERROR_RULES:
            invoices.add(doc.split("/")[0])
    return orders, invoices


def case_to_dict(case: ExceptionCase, with_audit: bool = False) -> dict[str, Any]:
    rule = REGISTRY.get(case.rule_code)
    data = {
        "id": case.id,
        "rule_code": case.rule_code,
        "rule_name": rule.name if rule else case.rule_code,
        "stage": case.stage,
        "severity": case.severity,
        "status": case.status,
        "order_id": case.order_id,
        "customer_id": case.customer_id,
        "document_id": case.document_id,
        "title": case.title,
        "detail": case.detail,
        "evidence": case.evidence,
        "financial_impact": str(case.financial_impact),
        "triage": case.triage,
        "detected_at": case.detected_at.isoformat(),
        "resolved_at": case.resolved_at.isoformat() if case.resolved_at else None,
        "resolution_note": case.resolution_note,
    }
    if with_audit:
        data["audit"] = [
            {"actor": a.actor, "action": a.action, "at": a.at.isoformat(), "payload": a.payload}
            for a in case.audit
        ]
    return data


def get_case(session: Session, case_id: int) -> ExceptionCase:
    case = session.get(ExceptionCase, case_id, options=[selectinload(ExceptionCase.audit)])
    if case is None:
        raise NotFound(f"Case {case_id} does not exist.")
    return case


def build_context(session: Session, ledger: Ledger, case: ExceptionCase) -> dict[str, Any]:
    customer = ledger.customers[case.customer_id]
    orders = [o for o in ledger.orders if o.customer_id == customer.id]
    open_ar = sum((i.open_amount for o in orders for i in original_invoices(o)), ZERO)

    lateness = [
        (p.received_at.date() - inv.due_date).days
        for o in orders
        for inv in original_invoices(o)
        for p in inv.payments
    ]
    linked = session.scalars(
        select(ExceptionCase.rule_code).where(
            ExceptionCase.order_id == case.order_id,
            ExceptionCase.id != case.id,
            ExceptionCase.status.in_(OPEN_STATUSES),
        )
    ).all()
    prior = session.scalar(
        select(func.count()).where(
            ExceptionCase.customer_id == customer.id,
            ExceptionCase.id != case.id,
            ExceptionCase.status.in_(OPEN_STATUSES),
        )
    )
    order = next((o for o in ledger.orders if o.id == case.order_id), None)
    return {
        "customer": {
            "id": customer.id,
            "name": customer.name,
            "region": customer.region,
            "payment_terms_days": customer.payment_terms_days,
            "credit_limit": str(customer.credit_limit),
            "open_ar": str(money(open_ar)),
            "utilisation": pct(open_ar, customer.credit_limit),
        },
        "payer": {
            "avg_days_late": round(mean(lateness), 1) if lateness else None,
            "payments": len(lateness),
            "prior_cases": prior or 0,
        },
        "order": order_summary(order) if order else None,
        "linked_rules": sorted(set(linked)),
    }


def triage_case(
    session: Session, case_id: int, reasoner: Reasoner, threshold: Decimal, as_of: date
) -> dict[str, Any]:
    case = get_case(session, case_id)
    if case.status not in OPEN_STATUSES:
        raise Conflict(f"Case {case_id} is already {humanize_status(case.status)}.")
    ledger = load_ledger(session, as_of)
    context = build_context(session, ledger, case)
    graph = build_triage_graph(reasoner, threshold)
    state = graph.invoke({"case": case_to_dict(case), "context": context})

    now = _now()
    case.triage = {
        "analysis": state["analysis"],
        "decision": state["decision"],
        "signals": state.get("signals", []),
        "steps": state.get("steps", []),
        "provider": state["provider"],
        "context": context,
        "at": now.isoformat(),
    }
    case.status = "triaged"
    case.audit.append(
        AuditEvent(
            actor=f"ai-triage:{state['provider']}",
            action="triaged",
            at=now,
            payload={
                "action": state["analysis"]["action"],
                "requires_approval": state["decision"]["requires_approval"],
            },
        )
    )
    session.commit()
    return case_to_dict(case, with_audit=True)


def resolve_case(
    session: Session, case_id: int, decision: str, actor: str, note: str | None
) -> dict[str, Any]:
    case = get_case(session, case_id)
    if case.status not in OPEN_STATUSES:
        raise Conflict(f"Case {case_id} is already {humanize_status(case.status)}.")
    if decision == "approve" and not case.triage:
        raise Conflict("Run triage before approving an action.")
    now = _now()
    case.status = "resolved" if decision == "approve" else "dismissed"
    case.resolved_at = now
    case.resolution_note = note
    action = case.triage["analysis"]["action"] if case.triage else None
    case.audit.append(
        AuditEvent(
            actor=actor,
            action="approved" if decision == "approve" else "dismissed",
            at=now,
            payload={"action": action, "note": note},
        )
    )
    session.commit()
    return case_to_dict(case, with_audit=True)


def order_summary(order: SalesOrder) -> dict[str, Any]:
    return {
        "id": order.id,
        "customer_id": order.customer_id,
        "customer": order.customer.name,
        "created_at": order.created_at.isoformat(),
        "requested_date": order.requested_date.isoformat(),
        "channel": order.channel,
        "net_value": str(money(order.net_value)),
        "lines": [
            {"line": ln.line_no, "sku": ln.sku, "qty": ln.qty, "unit_price": str(ln.unit_price)}
            for ln in order.lines
        ],
    }


def order_document_flow(ledger: Ledger, order_id: str) -> dict[str, Any]:
    order = next((o for o in ledger.orders if o.id == order_id), None)
    if order is None:
        raise NotFound(f"Order {order_id} does not exist.")
    docs: list[dict[str, Any]] = [
        {
            "type": "Sales order",
            "id": order.id,
            "at": order.created_at.isoformat(),
            "amount": str(money(order.net_value)),
            "status": "Created",
        }
    ]
    for d in order.deliveries:
        docs.append(
            {
                "type": "Delivery",
                "id": d.id,
                "at": d.shipped_at.isoformat(),
                "amount": None,
                "status": "Delivered" if d.delivered_at else "In transit",
                "detail": f"{d.carrier}, {sum(dl.qty for dl in d.lines)} units",
            }
        )
    for inv in order.invoices:
        docs.append(
            {
                "type": "Invoice",
                "id": inv.id,
                "at": inv.issued_at.isoformat(),
                "amount": str(money(inv.amount)),
                "status": "Paid"
                if inv.open_amount == 0 and inv.payments
                else ("Partially paid" if inv.payments else f"Due {inv.due_date:%d %b %Y}"),
            }
        )
        for p in inv.payments:
            docs.append(
                {
                    "type": "Payment",
                    "id": p.id,
                    "at": p.received_at.isoformat(),
                    "amount": str(p.amount),
                    "status": p.method,
                }
            )
    for r in order.returns:
        docs.append(
            {
                "type": "Return",
                "id": r.id,
                "at": r.created_at.isoformat(),
                "amount": None,
                "status": r.reason,
                "detail": f"{r.qty} x {r.sku}",
            }
        )
        if r.credit_memo_at:
            docs.append(
                {
                    "type": "Credit memo",
                    "id": f"CM-{r.id[3:]}",
                    "at": r.credit_memo_at.isoformat(),
                    "amount": str(r.credit_memo_amount),
                    "status": "Issued",
                }
            )
    docs.sort(key=lambda d: d["at"])
    return {
        "order": order_summary(order),
        "documents": docs,
        "events": [{"activity": e.activity, "at": e.at.isoformat()} for e in order_events(order)],
    }


def case_summary(session: Session) -> dict[str, Any]:
    by_stage: dict[str, dict[str, Any]] = defaultdict(lambda: {"cases": 0, "impact": ZERO})
    by_rule: dict[str, dict[str, Any]] = defaultdict(lambda: {"cases": 0, "impact": ZERO})
    by_severity: dict[str, int] = defaultdict(int)
    by_status: dict[str, int] = defaultdict(int)
    at_risk = ZERO
    for c in session.scalars(select(ExceptionCase)):
        by_status[c.status] += 1
        if c.status not in OPEN_STATUSES:
            continue
        at_risk += c.financial_impact
        by_stage[c.stage]["cases"] += 1
        by_stage[c.stage]["impact"] += c.financial_impact
        by_rule[c.rule_code]["cases"] += 1
        by_rule[c.rule_code]["impact"] += c.financial_impact
        by_severity[c.severity] += 1

    def rows(d: dict[str, dict[str, Any]], label: str) -> list[dict[str, Any]]:
        out = [
            {label: k, "cases": v["cases"], "impact": str(money(v["impact"]))} for k, v in d.items()
        ]
        return sorted(out, key=lambda r: Decimal(r["impact"]), reverse=True)

    rule_rows = rows(by_rule, "rule_code")
    for r in rule_rows:
        r["rule_name"] = REGISTRY[r["rule_code"]].name
    return {
        "open_cases": sum(v["cases"] for v in by_stage.values()),
        "value_at_risk": str(money(at_risk)),
        "by_stage": rows(by_stage, "stage"),
        "by_rule": rule_rows,
        "by_severity": dict(by_severity),
        "by_status": dict(by_status),
    }
