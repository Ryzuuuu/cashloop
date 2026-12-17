"""HTTP API."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import services
from app.analytics.kpis import compute_kpis, customer_exposure, monthly_trend
from app.analytics.process import mine
from app.config import Settings
from app.docs_gen import build_brd
from app.ledger import load_ledger
from app.models import Customer, ExceptionCase, SalesOrder
from app.rules import REGISTRY

router = APIRouter(prefix="/api")


def get_session(request: Request):
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


class ResolveRequest(BaseModel):
    decision: Literal["approve", "dismiss"]
    actor: str = Field(min_length=2, max_length=64)
    note: str | None = Field(default=None, max_length=1000)


@router.get("/health")
def health(session: SessionDep, request: Request) -> dict:
    session.execute(select(1))
    return {"status": "ok", "reasoner": request.app.state.reasoner.name}


@router.get("/overview")
def overview(session: SessionDep, settings: SettingsDep) -> dict:
    ledger = load_ledger(session, settings.today())
    flagged_orders, billing_errors = services.flagged_sets(session)
    return {
        "kpis": compute_kpis(ledger, flagged_orders, billing_errors),
        "cases": services.case_summary(session),
        "trend": monthly_trend(ledger),
        "exposure": customer_exposure(ledger),
    }


@router.get("/process")
def process(session: SessionDep, settings: SettingsDep) -> dict:
    return mine(load_ledger(session, settings.today()))


@router.get("/rules")
def rules() -> list[dict]:
    return [
        {
            "code": r.code,
            "name": r.name,
            "stage": r.stage,
            "requirement": r.requirement,
            "rationale": r.rationale,
        }
        for r in REGISTRY.values()
    ]


@router.post("/detect")
def detect(session: SessionDep, settings: SettingsDep) -> dict:
    return asdict(services.sync_cases(session, load_ledger(session, settings.today())))


SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


@router.get("/cases")
def list_cases(
    session: SessionDep,
    status: Literal["open", "all", "closed"] = "open",
    severity: str | None = None,
    stage: str | None = None,
    rule: str | None = None,
    q: Annotated[str | None, Query(max_length=64)] = None,
    sort: Literal["impact", "severity", "recent"] = "impact",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    stmt = select(ExceptionCase, Customer.name).join(
        Customer, Customer.id == ExceptionCase.customer_id
    )
    if status == "open":
        stmt = stmt.where(ExceptionCase.status.in_(services.OPEN_STATUSES))
    elif status == "closed":
        stmt = stmt.where(ExceptionCase.status.not_in(services.OPEN_STATUSES))
    if severity:
        stmt = stmt.where(ExceptionCase.severity == severity)
    if stage:
        stmt = stmt.where(ExceptionCase.stage == stage)
    if rule:
        stmt = stmt.where(ExceptionCase.rule_code == rule)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                ExceptionCase.order_id.ilike(like),
                ExceptionCase.document_id.ilike(like),
                ExceptionCase.title.ilike(like),
                Customer.name.ilike(like),
            )
        )
    rows = session.execute(stmt).all()
    if sort == "impact":
        rows.sort(key=lambda r: r[0].financial_impact, reverse=True)
    elif sort == "severity":
        rows.sort(key=lambda r: (SEVERITY_RANK[r[0].severity], -r[0].financial_impact))
    else:
        rows.sort(key=lambda r: (r[0].detected_at, r[0].id), reverse=True)
    items = []
    for case, customer_name in rows[offset : offset + limit]:
        item = services.case_to_dict(case)
        item["customer"] = customer_name
        item.pop("triage")
        item["triaged"] = case.triage is not None
        items.append(item)
    return {"total": len(rows), "items": items}


def _case_or_404(fn, *args):
    try:
        return fn(*args)
    except services.NotFound as e:
        raise HTTPException(404, str(e)) from e
    except services.Conflict as e:
        raise HTTPException(409, str(e)) from e


@router.get("/cases/{case_id}")
def get_case(case_id: int, session: SessionDep) -> dict:
    case = _case_or_404(services.get_case, session, case_id)
    data = services.case_to_dict(case, with_audit=True)
    customer = session.get(Customer, case.customer_id)
    data["customer"] = customer.name if customer else case.customer_id
    return data


@router.post("/cases/{case_id}/triage")
def triage(case_id: int, session: SessionDep, settings: SettingsDep, request: Request) -> dict:
    return _case_or_404(
        services.triage_case,
        session,
        case_id,
        request.app.state.reasoner,
        settings.approval_threshold,
        settings.today(),
    )


@router.post("/cases/{case_id}/resolve")
def resolve(case_id: int, body: ResolveRequest, session: SessionDep) -> dict:
    return _case_or_404(
        services.resolve_case, session, case_id, body.decision, body.actor, body.note
    )


@router.get("/orders")
def list_orders(
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[dict]:
    stmt = select(SalesOrder, Customer.name).join(Customer)
    if q:
        stmt = stmt.where(or_(SalesOrder.id.ilike(f"%{q}%"), Customer.name.ilike(f"%{q}%")))
    stmt = stmt.order_by(SalesOrder.created_at.desc()).limit(limit)
    open_cases = dict(
        session.execute(
            select(ExceptionCase.order_id, func.count())
            .where(ExceptionCase.status.in_(services.OPEN_STATUSES))
            .group_by(ExceptionCase.order_id)
        ).all()
    )
    return [
        {
            "id": o.id,
            "customer": name,
            "created_at": o.created_at.isoformat(),
            "open_cases": open_cases.get(o.id, 0),
        }
        for o, name in session.execute(stmt).all()
    ]


@router.get("/orders/{order_id}")
def order_detail(order_id: str, session: SessionDep, settings: SettingsDep) -> dict:
    ledger = load_ledger(session, settings.today())
    flow = _case_or_404(services.order_document_flow, ledger, order_id)
    cases = session.scalars(select(ExceptionCase).where(ExceptionCase.order_id == order_id))
    flow["cases"] = [services.case_to_dict(c) for c in cases]
    return flow


@router.get("/docs/brd")
def brd(session: SessionDep, settings: SettingsDep) -> dict:
    ledger = load_ledger(session, settings.today())
    flagged_orders, billing_errors = services.flagged_sets(session)
    return build_brd(
        compute_kpis(ledger, flagged_orders, billing_errors),
        mine(ledger),
        services.case_summary(session),
    )
