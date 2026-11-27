"""Runtime settings (environment-driven) and YAML business configuration.

Settings come from environment variables prefixed ``SATIM_`` (or a ``.env`` file at the
repository root). Business parameters live in ``config/*.yaml`` so that business documents
change parameters, not code (ADR-013).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SATIM_",
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    raw_dir: Path = REPO_ROOT / "data" / "raw"
    outputs_dir: Path = REPO_ROOT / "outputs"
    db_path: Path = REPO_ROOT / "data" / "processed" / "satim.duckdb"
    config_dir: Path = REPO_ROOT / "config"
    # Operator acknowledgements and notes: SQLite, separate from the read-only DuckDB.
    actions_db_path: Path = REPO_ROOT / "data" / "processed" / "operator_actions.sqlite"
    # Local model server for Ask SATIM; None = the url in config/assistant.yaml.
    llm_url: str | None = None
    pan_secret: str = Field(min_length=1)
    seed: int = 42
    # Dashboard accounts (config/users.yaml). Demo defaults; override in .env.
    supervisor_password: str = Field(default="supervisor", min_length=1)
    manager_password: str = Field(default="manager", min_length=1)
    # API (NFR-10): CORS limited to the UI origins (Vite dev server, nginx in Docker).
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:8080"]

    @field_validator(
        "raw_dir", "outputs_dir", "db_path", "config_dir", "actions_db_path", mode="after"
    )
    @classmethod
    def _absolute(cls, p: Path) -> Path:
        return p if p.is_absolute() else (REPO_ROOT / p)

    @property
    def submission_path(self) -> Path:
        return self.outputs_dir / "y_pred_anomalies.csv"

    @property
    def reports_dir(self) -> Path:
        return self.outputs_dir / "reports"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


class ConfigError(ValueError):
    """A config/*.yaml file is missing or malformed."""


def load_config(name: str, settings: Settings | None = None) -> dict[str, Any]:
    """Read ``config/<name>.yaml`` as a dict."""
    config_dir = settings.config_dir if settings else REPO_ROOT / "config"
    path = config_dir / f"{name}.yaml"
    if not path.is_file():
        raise ConfigError(f"missing config file: {path}")
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a YAML mapping")
    return data
