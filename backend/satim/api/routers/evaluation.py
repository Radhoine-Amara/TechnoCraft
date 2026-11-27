from __future__ import annotations

import hashlib

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Response

from satim.api.deps import get_app_settings, get_db
from satim.api.repositories import evaluation as repo
from satim.api.repositories import meta
from satim.api.schemas import DataQuality, ModelReport
from satim.config import Settings

router = APIRouter(tags=["evaluation"])

SUBMISSION = "y_pred_anomalies.csv"


@router.get("/model/report", response_model=ModelReport, summary="Validation metrics per model")
def model_report(con: duckdb.DuckDBPyConnection = Depends(get_db)) -> ModelReport:
    return ModelReport.model_validate(repo.model_report(con, meta.latest_run_id(con)))


@router.get("/data-quality", response_model=DataQuality, summary="Cleaning summary")
def data_quality(con: duckdb.DuckDBPyConnection = Depends(get_db)) -> DataQuality:
    return DataQuality.model_validate(repo.data_quality(con))


@router.get(
    "/export/predictions",
    summary="Download the submission file exactly as the pipeline wrote it",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "y_pred_anomalies.csv"}},
)
def export_predictions(settings: Settings = Depends(get_app_settings)) -> Response:
    path = settings.outputs_dir / SUBMISSION
    if not path.is_file():
        raise HTTPException(503, "No submission file yet. Run `make pipeline` first.")
    data = path.read_bytes()  # served byte-for-byte: never re-serialised
    return Response(
        content=data,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{SUBMISSION}"',
            "X-Content-SHA256": hashlib.sha256(data).hexdigest(),
        },
    )
