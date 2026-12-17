"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import services
from app.agent.reasoners import build_reasoner
from app.api.routes import router
from app.config import Settings, get_settings
from app.db import Base, make_engine, make_session_factory
from app.ledger import load_ledger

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
    app.state.reasoner = build_reasoner(settings.gemini_api_key, settings.gemini_model)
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
