"""API fixtures: every test gets its own copy of the DuckDB built by one fixture pipeline run."""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from satim.api.main import create_app
from satim.config import Settings


@pytest.fixture
def api_settings(pipeline_result, tmp_path) -> Settings:
    built, _, _ = pipeline_result
    db = tmp_path / "satim.duckdb"
    shutil.copyfile(built.db_path, db)
    return built.model_copy(
        update={
            "db_path": db,
            "outputs_dir": built.outputs_dir,
            "actions_db_path": tmp_path / "operator_actions.sqlite",
            "llm_url": "http://127.0.0.1:9",  # nothing listens: tests never reach a real model
        }
    )


@pytest.fixture
def client(api_settings):
    with TestClient(create_app(api_settings)) as c:
        yield c


@pytest.fixture
def client_without_db(api_settings, tmp_path):
    s = api_settings.model_copy(update={"db_path": tmp_path / "absent" / "satim.duckdb"})
    with TestClient(create_app(s)) as c:
        yield c
