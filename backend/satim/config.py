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
    # Live payments (config/live.yaml): their own SQLite file, never the official DuckDB.
    live_db_path: Path = REPO_ROOT / "data" / "processed" / "live.sqlite"
    # Key of the system that sends live payments (X-API-Key). Demo default; replace in .env.
    live_api_key: str = Field(default="live-demo-key", min_length=1)
    # Alert email (config/notifications.yaml): mode and server can be set here instead.
    notify_mode: str | None = None  # dry_run | smtp
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_sender: str | None = None
    # Local model server for Ask SATIM; None = the url in config/assistant.yaml.
    llm_url: str | None = None
    pan_secret: str = Field(min_length=1)
    seed: int = 42
    # Replaces demo passwords of config/users.yaml: JSON {"username": "password"}.
    passwords: dict[str, str] = Field(default_factory=dict)
    # API (NFR-10): CORS limited to the UI origins (Vite dev server, nginx in Docker).
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:8080"]

    @field_validator(
        "raw_dir",
        "outputs_dir",
        "db_path",
        "config_dir",
        "actions_db_path",
        "live_db_path",
        mode="after",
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
