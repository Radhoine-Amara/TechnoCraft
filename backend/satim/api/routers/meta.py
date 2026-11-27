from __future__ import annotations

import hashlib

import duckdb
from fastapi import APIRouter, Depends, Request

from satim.api.deps import DbMissing, get_app_settings, get_db
from satim.api.repositories import meta as repo
from satim.api.schemas import Compliance, FilterOptions, Health, Option, Traceability
from satim.config import Settings, load_config

router = APIRouter(tags=["meta"])


@router.get("/health", response_model=Health, summary="Liveness, database and assistant status")
def health(request: Request, settings: Settings = Depends(get_app_settings)) -> Health:
    llm = "up" if request.app.state.llm.available() else "down"
    if not settings.db_path.is_file():
        return Health(status="degraded", db="missing", db_run_id=None, llm=llm)
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        run_id = repo.latest_run_id(con)
    finally:
        con.close()
    return Health(status="ok", db="ok", db_run_id=run_id, llm=llm)


@router.get(
    "/meta/compliance",
    response_model=Compliance,
    summary="Privacy and vocabulary self-check on live responses (cached)",
    description="Reports counts only, never the matched text. See `limitations` for what it "
    "does not cover.",
)
async def compliance_check(
    request: Request, settings: Settings = Depends(get_app_settings)
) -> Compliance:
    if not settings.db_path.is_file():
        raise DbMissing("database file is missing")
    result = await request.app.state.compliance.get(request.app, settings)
    return Compliance.model_validate(result)


@router.get(
    "/meta/traceability",
    response_model=Traceability,
    summary="Requirement -> endpoint -> test map, with the run that produced the data",
)
def traceability(
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Traceability:
    run = con.execute(
        "SELECT run_id, submission_sha256 FROM pipeline_runs "
        "ORDER BY finished_at DESC, run_id DESC LIMIT 1"
    ).fetchone()
    run_id, run_sha = run if run else (None, None)
    path = settings.submission_path
    file_sha = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    return Traceability(
        run_id=run_id,
        submission_sha256=run_sha,
        submission_file_sha256=file_sha,
        submission_matches_run=file_sha is not None and file_sha == run_sha,
        requirements=load_config("traceability", settings)["requirements"],
    )


@router.get("/meta/filters", response_model=FilterOptions, summary="Options for every filter")
def filters(
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> FilterOptions:
    channel_labels: dict[str, str] = load_config("cleaning", settings).get("channel_labels", {})
    date_min, date_max = repo.date_range(con)
    return FilterOptions(
        merchants=repo.merchants(con),
        categories=[Option(value=c, label=c) for c in repo.distinct_values(con, "category")],
        channels=[
            Option(value=c, label=channel_labels.get(c, c.capitalize()))
            for c in repo.distinct_values(con, "channel")
        ],
        statuses=[
            Option(value=s, label=s.capitalize()) for s in repo.distinct_values(con, "status")
        ],
        date_min=date_min,
        date_max=date_max,
        test_start=repo.test_start(con),
    )
