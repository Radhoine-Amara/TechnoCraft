from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixtures.synth import make_raw_dataset  # noqa: E402

from satim.config import Settings  # noqa: E402


@pytest.fixture(scope="session")
def _raw_template(tmp_path_factory) -> Path:
    return make_raw_dataset(tmp_path_factory.mktemp("raw_template"))


@pytest.fixture
def raw_dir(_raw_template, tmp_path) -> Path:
    """A fresh, mutable copy of the synthetic dataset per test."""
    dst = tmp_path / "raw"
    shutil.copytree(_raw_template, dst)
    return dst


@pytest.fixture
def settings(raw_dir, tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        raw_dir=raw_dir,
        outputs_dir=tmp_path / "outputs",
        db_path=tmp_path / "processed" / "satim.duckdb",
        pan_secret="test-secret",
    )


@pytest.fixture(scope="session")
def pipeline_result(tmp_path_factory, _raw_template):
    """One full pipeline run on the fixture, shared by read-only tests."""
    from satim.pipeline.run import prepare, run_pipeline

    tmp = tmp_path_factory.mktemp("run")
    s = Settings(
        _env_file=None,
        raw_dir=_raw_template,
        outputs_dir=tmp / "outputs",
        db_path=tmp / "satim.duckdb",
        pan_secret="test-secret",
    )
    return s, run_pipeline(s), prepare(s)
