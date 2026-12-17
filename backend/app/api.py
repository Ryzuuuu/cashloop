"""HTTP API and the FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import services
from app.agent import build_reasoner
from app.analytics import build_brd, compute_kpis, customer_exposure, mine, monthly_trend
from app.core import Base, Settings, get_settings, make_engine, make_session_factory
from app.models import Customer, ExceptionCase, SalesOrder, load_ledger
from app.rules import REGISTRY, SEVERITIES, SEVERITY_BANDS, STAGES

router = APIRouter(prefix="/api")


def get_session(request: Request):
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def current_settings(request: Request) -> Settings:
    return request.app.state.settings


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(current_settings)]


class ResolveRequest(BaseModel):
    decision: Literal["approve", "dismiss"]
    actor: str = Field(max_length=64)
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("actor", "note", mode="before")
    @classmethod
    def strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def check(self):
        if len(self.actor) < 2:
            raise ValueError("actor must name a person (at least 2 characters)")
        if self.decision == "dismiss" and not self.note:
            raise ValueError("a note is required to dismiss a case")
        return self


def _like(q: str) -> str:
    """A LIKE pattern that matches q literally, so % and _ are not wildcards."""
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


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


@router.get("/meta")
def meta(settings: SettingsDep, request: Request) -> dict:
    """Everything the UI needs to build its filters and explain its policies."""
    return {
        "as_of": settings.today().isoformat(),
        "reasoner": request.app.state.reasoner.name,
        "approval_threshold": str(settings.approval_threshold),
        "stages": list(STAGES),
        "severities": list(SEVERITIES),
        "severity_bands": [{"severity": s, "from": str(v)} for s, v in SEVERITY_BANDS],
        "statuses": {"open": list(services.OPEN_STATUSES), "closed": services.CLOSED_STATUSES},
        "rules": [
            {
                "code": r.code,
                "name": r.name,
                "stage": r.stage,
                "requirement": r.requirement,
                "rationale": r.rationale,
            }
            for r in REGISTRY.values()
        ],
    }


@router.post("/detect")
def detect(session: SessionDep, settings: SettingsDep) -> dict:
    return asdict(services.sync_cases(session, load_ledger(session, settings.today())))


SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITIES)}


@router.get("/cases")
def list_cases(
    session: SessionDep,
    status: Literal["open", "all", "closed"] = "open",
    severity: Literal[SEVERITIES] | None = None,  # type: ignore[valid-type]
    stage: Literal[STAGES] | None = None,  # type: ignore[valid-type]
    rule: Literal[tuple(REGISTRY)] | None = None,  # type: ignore[valid-type]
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
    if q and q.strip():
        like = _like(q.strip())
        stmt = stmt.where(
            or_(
                *(
                    col.ilike(like, escape="\\")
                    for col in (
                        ExceptionCase.order_id,
                        ExceptionCase.document_id,
                        ExceptionCase.title,
                        Customer.name,
                    )
                )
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
    if q and q.strip():
        like = _like(q.strip())
        stmt = stmt.where(
            or_(SalesOrder.id.ilike(like, escape="\\"), Customer.name.ilike(like, escape="\\"))
        )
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


log = logging.getLogger("cashloop")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)
    factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(engine)
        with factory() as session:
            as_of = settings.today()
            if services.seed_if_empty(session, settings.seed, settings.order_count, as_of):
                log.info("seeded %s synthetic orders as of %s", settings.order_count, as_of)
            result = services.sync_cases(session, load_ledger(session, as_of))
            log.info("detection: %s", result)
        yield
        engine.dispose()

    app = FastAPI(
        title="Cashloop API",
        description="Order-to-Cash process intelligence: controls, process mining and "
        "AI-assisted exception triage.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.session_factory = factory
    app.state.reasoner = build_reasoner(
        settings.gemini_api_key, settings.gemini_model, settings.gemini_fallback_model
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(router)
    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app()
