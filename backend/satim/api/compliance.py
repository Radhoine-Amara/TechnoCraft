"""Compliance self-check (feature #13): scans live API responses and the stored tables.

The result reports only counts. It never contains the matched text, so it cannot leak a card number
or repeat a forbidden word.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

import duckdb

from satim.api import API_PREFIX
from satim.config import Settings, load_config
from satim.pipeline.store import FORBIDDEN_COLUMNS
from satim.wording import find_forbidden

# Masked format used in the official files, e.g. "5054 12** **** 3456".
_MASKED = re.compile(r"(?<![\d*])\d{4}[ -]?\d{2}\*{2}[ -]?\*{4}[ -]?\d{4}(?![\d*])")
# 13-19 digits, optionally grouped by single spaces or dashes. Not part of a decimal number
# (so "0.9367293964957819" is ignored) and confirmed with the Luhn checksum.
_DIGITS = re.compile(r"(?<![\d.])\d(?:[ -]?\d){12,18}(?![\d.])")

LIMITATIONS = (
    "Checks a sample of endpoints and records (see endpoints_scanned), not every request "
    "or filter combination.",
    "Card numbers are found by pattern: the masked format of the source files, and 13 to 19 "
    "digit numbers that pass the Luhn check. Numbers written another way would not be found.",
    "Vocabulary is checked against the list in config/wording.yaml (English and French). "
    "Words that are not on the list are not detected.",
    "Only API responses and table columns are checked, not the dashboard's own text or logs.",
    "Read-only access is checked for this API process during the scan only.",
    "This is an automated self-check, not a security audit or a certification.",
)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def count_card_numbers(text: str) -> int:
    hits = len(_MASKED.findall(text))
    for m in _DIGITS.finditer(text):
        if _luhn(re.sub(r"[ -]", "", m.group())):
            hits += 1
    return hits


def _now() -> float:
    return time.monotonic()


def _cfg(settings: Settings) -> dict:
    return load_config("compliance", settings)


def cache_seconds(settings: Settings) -> float:
    return float(_cfg(settings)["cache_seconds"])


async def _get(app, path: str) -> tuple[int, str]:
    """Call this app in-process (no network), exactly as a client would."""
    url = urlsplit(path)
    status, body = 0, []
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": url.path,
        "raw_path": url.path.encode(),
        "query_string": url.query.encode(),
        "root_path": "",
        "headers": [(b"host", b"127.0.0.1")],
        "client": ("127.0.0.1", 0),
        "server": ("127.0.0.1", 80),
    }

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        elif message["type"] == "http.response.body":
            body.append(message.get("body", b""))

    await app(scope, receive, send)
    return status, b"".join(body).decode("utf-8", errors="replace")


def _ids(con: duckdb.DuckDBPyConnection, cfg: dict) -> dict[str, list[str]]:
    def col(sql: str, n: int) -> list[str]:
        return [r[0] for r in con.execute(sql, [n]).fetchall()]

    return {
        "anomalies": col(
            "SELECT anomaly_id FROM anomaly_explanations "
            "ORDER BY anomaly_score DESC, anomaly_id LIMIT ?",
            int(cfg["anomaly_details"]),
        ),
        "merchants": col(
            "SELECT merchant_id FROM merchant_daily GROUP BY 1 "
            "ORDER BY sum(CAST(is_anomaly AS INTEGER)) DESC, 1 LIMIT ?",
            int(cfg["merchant_pages"]),
        ),
    }


async def _paths(app, con: duckdb.DuckDBPyConnection, cfg: dict) -> list[str]:
    p = API_PREFIX
    paths = [
        f"{p}/health",
        f"{p}/meta/filters",
        f"{p}/meta/traceability",
        f"{p}/overview/kpis",
        f"{p}/overview/timeseries",
        *(f"{p}/overview/breakdown?by={b}" for b in ("channel", "category", "merchant")),
        f"{p}/merchants?page_size=200",
        f"{p}/transactions?page_size=200",
        f"{p}/anomalies?page_size=200",
        f"{p}/incidents?page_size=200",
        f"{p}/model/report",
        f"{p}/data-quality",
        f"{p}/export/predictions",
        f"{p}/forecasts",
        f"{p}/forecasts/backtest",
        f"{p}/pipeline/runs",
    ]
    ids = _ids(con, cfg)
    paths += [f"{p}/anomalies/{quote(a)}" for a in ids["anomalies"]]
    for m in map(quote, ids["merchants"]):
        paths += [
            f"{p}/merchants/{m}",
            f"{p}/merchants/{m}/timeseries",
            f"{p}/merchants/{m}/hourly",
            f"{p}/forecasts?merchant_id={m}",
            f"{p}/reports/merchant-brief/{m}",
        ]
    status, text = await _get(app, f"{p}/incidents?page_size={int(cfg['incident_details'])}")
    if status == 200:
        paths += [f"{p}/incidents/{quote(i['incident_id'])}" for i in json.loads(text)["items"]]
    return paths


def _card_columns(con: duckdb.DuckDBPyConnection) -> int:
    marks = ", ".join("?" * len(FORBIDDEN_COLUMNS))
    (n,) = con.execute(
        f"SELECT count(*) FROM information_schema.columns WHERE lower(column_name) IN ({marks})",
        [c.lower() for c in FORBIDDEN_COLUMNS],
    ).fetchone()
    return int(n)


def _write_refused(db_path: Path) -> bool:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        con.execute("CREATE TABLE _compliance_probe (x INTEGER)")
    except duckdb.Error:
        return True
    finally:
        con.close()
    return False


def _fingerprint(path: Path) -> tuple[int, int]:
    st = path.stat()
    return st.st_mtime_ns, st.st_size


async def run_checks(app, settings: Settings) -> dict:
    cfg = _cfg(settings)
    before = _fingerprint(settings.db_path)
    con = duckdb.connect(str(settings.db_path), read_only=True)
    try:
        card_columns = _card_columns(con)
        paths = await _paths(app, con, cfg)
    finally:
        con.close()
    card_hits = word_hits = 0
    for path in paths:
        _, text = await _get(app, path)
        card_hits += count_card_numbers(text) + text.lower().count("masked_pan")
        word_hits += len(find_forbidden(text))
    writes = int(not _write_refused(settings.db_path)) + int(
        _fingerprint(settings.db_path) != before
    )
    n = len(paths)
    checks = [
        ("no_card_number_column", card_columns, 0),
        ("no_card_numbers_in_responses", card_hits, n),
        ("no_forbidden_terms_in_responses", word_hits, n),
        ("api_is_read_only", writes, n),
    ]
    return {
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "checks": [
            {"name": name, "passed": hits == 0, "endpoints_scanned": scanned, "hits_count": hits}
            for name, hits, scanned in checks
        ],
        "limitations": list(LIMITATIONS),
    }


class ComplianceCache:
    """One scan at a time; the result is reused for ``cache_seconds``."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._result: dict | None = None
        self._expires = 0.0

    async def get(self, app, settings: Settings) -> dict:
        async with self._lock:
            if self._result is None or _now() >= self._expires:
                self._result = await run_checks(app, settings)
                self._expires = _now() + cache_seconds(settings)
            return self._result
