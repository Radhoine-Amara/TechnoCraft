from __future__ import annotations

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Request

from satim.api.accounts import Accounts, User
from satim.api.deps import get_db
from satim.api.runner import PipelineRunner, RunInProgress
from satim.api.schemas import PipelineRuns, RunState
from satim.api.security import get_accounts, require_supervisor

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


def get_runner(request: Request) -> PipelineRunner:
    return request.app.state.runner


@router.get("/runs", response_model=PipelineRuns, summary="Stored run and the current run state")
def list_runs(
    con: duckdb.DuckDBPyConnection = Depends(get_db),
    runner: PipelineRunner = Depends(get_runner),
) -> PipelineRuns:
    cur = con.execute(
        "SELECT run_id, status, finished_at, threshold, submission_sha256 FROM pipeline_runs "
        "ORDER BY finished_at DESC, run_id DESC"
    )
    cols = [d[0] for d in cur.description]
    runs = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    return PipelineRuns.model_validate({"current": runner.state, "runs": runs})


@router.post(
    "/runs",
    response_model=RunState,
    status_code=202,
    summary="Start a pipeline run in the background (supervisor; one at a time)",
    responses={
        401: {"description": "Not signed in."},
        403: {"description": "Not the supervisor."},
        409: {"description": "A run is already in progress."},
    },
)
def start_run(
    user: User = Depends(require_supervisor),
    accounts: Accounts = Depends(get_accounts),
    runner: PipelineRunner = Depends(get_runner),
) -> RunState:
    try:
        state = runner.start()
    except RunInProgress:
        raise HTTPException(409, "A pipeline run is already in progress.") from None
    accounts.record(user, "pipeline_run_started")
    return RunState.model_validate(state)
