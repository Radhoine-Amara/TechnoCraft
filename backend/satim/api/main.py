"""FastAPI app factory. Run with ``uvicorn --factory satim.api.main:create_app`` (binds 127.0.0.1
via the Makefile; NFR-10)."""

from __future__ import annotations

import logging
import re
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from satim.api import API_PREFIX, API_VERSION
from satim.api.actions import ActionStore
from satim.api.compliance import ComplianceCache
from satim.api.errors import install_error_handlers
from satim.api.routers import (
    evaluation,
    forecasts,
    incidents,
    merchants,
    meta,
    overview,
    pipeline,
    records,
    reports,
)
from satim.api.runner import PipelineRunner
from satim.config import Settings, get_settings

log = logging.getLogger("satim.api")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(
        title="SATIM Payment Anomaly Intelligence API",
        version=API_VERSION,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
    )
    app.state.settings = settings or get_settings()
    app.state.actions = ActionStore(app.state.settings.actions_db_path)
    app.state.runner = PipelineRunner(app.state.settings)
    app.state.compliance = ComplianceCache()

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        incoming = request.headers.get("X-Request-ID", "")
        rid = incoming if _REQUEST_ID.match(incoming) else uuid.uuid4().hex
        request.state.request_id = rid
        t0 = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        log.info(
            "%s %s %s %.1fms request_id=%s",
            request.method,
            request.url.path,
            response.status_code,
            1000 * (time.perf_counter() - t0),
            rid,
        )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app.state.settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    install_error_handlers(app)
    for router in (
        meta.router,
        overview.router,
        merchants.router,
        records.transactions_router,
        records.anomalies_router,
        evaluation.router,
        incidents.router,
        pipeline.router,
        forecasts.router,
        reports.router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    return app
