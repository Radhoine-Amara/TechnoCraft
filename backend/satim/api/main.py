"""FastAPI app factory. Run with ``uvicorn --factory satim.api.main:create_app`` (binds 127.0.0.1
via the Makefile; NFR-10)."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from satim.api import API_PREFIX, API_VERSION
from satim.api.accounts import Accounts
from satim.api.actions import ActionStore
from satim.api.assistant.llm import OllamaClient
from satim.api.calendar import CalendarStore
from satim.api.compliance import ComplianceCache
from satim.api.errors import install_error_handlers
from satim.api.merchant_contacts import MerchantContacts
from satim.api.notifications import Notifier
from satim.api.report_schedules import ReportScheduler, ScheduleStore
from satim.api.routers import (
    assistant,
    auth,
    calendar,
    evaluation,
    forecasts,
    incidents,
    live,
    merchant_contacts,
    merchants,
    meta,
    notifications,
    overview,
    pipeline,
    records,
    report_schedules,
    reports,
)
from satim.api.runner import PipelineRunner
from satim.config import Settings, get_settings, load_config
from satim.live.service import LiveService

log = logging.getLogger("satim.api")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")


def ollama_client(settings: Settings) -> OllamaClient:
    cfg = load_config("assistant", settings)
    return OllamaClient(
        url=settings.llm_url or cfg["url"],
        model=cfg["model"],
        options=cfg["options"],
        timeout=float(cfg["timeout_seconds"]),
        health={"timeout": cfg["health_timeout_seconds"], "cache": cfg["health_cache_seconds"]},
        keep_alive=str(cfg["keep_alive"]),
    )


def notifier(settings: Settings) -> Notifier:
    cfg = load_config("notifications", settings)
    smtp = dict(cfg["smtp"])
    for key in ("host", "port", "user", "password", "sender"):
        value = getattr(settings, f"smtp_{key}")
        if value is not None:
            smtp[key] = value
    mode = settings.notify_mode or cfg["mode"]
    if mode not in ("dry_run", "smtp"):
        raise ValueError("notification mode must be dry_run or smtp")
    return Notifier(settings.actions_db_path, {"mode": mode, "smtp": smtp})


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
    app.state.calendar = CalendarStore(app.state.settings.actions_db_path)
    app.state.merchant_contacts = MerchantContacts(app.state.settings.actions_db_path)
    app.state.accounts = Accounts(
        load_config("users", app.state.settings),
        app.state.settings.passwords,
        app.state.settings.actions_db_path,
    )
    app.state.runner = PipelineRunner(app.state.settings)
    app.state.notifier = notifier(app.state.settings)
    app.state.live = LiveService(app.state.settings, app.state.notifier)
    app.state.report_scheduler = ReportScheduler(
        app.state.settings, app.state.notifier, ScheduleStore(app.state.settings.actions_db_path)
    )
    check = float(load_config("notifications", app.state.settings).get("report_check_seconds", 0))
    if check > 0:
        app.state.report_scheduler.start(check)
    app.state.compliance = ComplianceCache()
    app.state.llm = ollama_client(app.state.settings)
    if load_config("assistant", app.state.settings).get("warm_up"):
        threading.Thread(target=app.state.llm.warm_up, name="llm-warm-up", daemon=True).start()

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
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID", "Authorization", "X-API-Key"],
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
        assistant.router,
        auth.router,
        calendar.router,
        merchant_contacts.router,
        report_schedules.router,
        notifications.router,
        live.router,
        live.alerts_router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    return app
