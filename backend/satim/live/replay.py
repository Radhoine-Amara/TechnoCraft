"""Demo: play official test payments through the live API, one simulated time slot at a time.

    python -m satim.live.replay --from 2026-10-25 --to 2026-10-27 --speed 720

At ``--speed 720`` one simulated hour lasts 5 seconds, so a day takes 2 minutes. The program acts
as an outside sending system: it only uses the HTTP API and its key, never the databases.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from datetime import date, datetime
from pathlib import Path

from satim.pipeline.ingest import TX_COLUMNS

Batch = list[dict[str, str]]


def load_rows(path: Path, first: date, last: date) -> Batch:
    """Payments dated ``first``..``last`` (inclusive), in time order, official columns only."""
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = [{c: r.get(c) or "" for c in TX_COLUMNS} for r in csv.DictReader(fh)]
    lo, hi = first.isoformat(), last.isoformat()
    picked = [r for r in rows if lo <= r["transaction_date"].strip()[:10] <= hi]
    return sorted(picked, key=lambda r: r["transaction_date"].strip())


def _slot(text: str, minutes: int) -> str | None:
    try:
        ts = datetime.strptime(text.strip()[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    start = (ts.hour * 60 + ts.minute) // minutes * minutes
    return f"{ts:%Y-%m-%d} {start // 60:02d}:{start % 60:02d}"


def slots(rows: Sequence[dict[str, str]], minutes: int) -> list[tuple[str, Batch]]:
    """Group consecutive payments by time slot. Rows with an unreadable date stay with the
    previous slot, so the API (not this program) decides what to reject."""
    out: list[tuple[str, Batch]] = []
    for row in rows:
        label = _slot(row["transaction_date"], minutes)
        if out and (label is None or label == out[-1][0]):
            out[-1][1].append(row)
        else:
            out.append((label or "unknown", [row]))
    return out


def run(
    rows: Sequence[dict[str, str]],
    send: Callable[[Batch], object],
    sleep: Callable[[float], object],
    minutes: int,
    speed: float,
    max_batch: int = 1000,
    report: Callable[[str, int], object] = lambda label, n: None,
) -> dict:
    """Send each slot (split to ``max_batch``), waiting one slot of simulated time between them."""
    if speed <= 0 or minutes <= 0:
        raise ValueError("speed and minutes must be positive")
    groups = slots(rows, minutes)
    for i, (label, batch) in enumerate(groups):
        for start in range(0, len(batch), max_batch):
            send(batch[start : start + max_batch])
        report(label, len(batch))
        if i < len(groups) - 1:
            sleep(minutes * 60 / speed)
    return {"slots": len(groups), "payments": len(rows)}


def _post(url: str, body: dict, headers: dict[str, str]) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        raw = response.read()
    return json.loads(raw) if raw else {}


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--file", type=Path, default=Path("data/raw/X_test_transactions.csv"))
    p.add_argument("--from", dest="first", type=date.fromisoformat, default=date(2026, 10, 25))
    p.add_argument("--to", dest="last", type=date.fromisoformat, default=date(2026, 10, 27))
    p.add_argument("--minutes", type=int, default=60, help="simulated minutes per slot")
    p.add_argument("--speed", type=float, default=720, help="simulated seconds per real second")
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--key", default="live-demo-key", help="X-API-Key of the live API")
    args = p.parse_args(argv)

    if not args.file.is_file():
        print(f"File not found: {args.file}")
        return 1
    rows = load_rows(args.file, args.first, args.last)
    if not rows:
        print(f"No payments between {args.first} and {args.last} in {args.file}.")
        return 1
    endpoint = args.url.rstrip("/") + "/api/v1/live/transactions"
    totals = {"accepted": 0, "rejected": 0}

    def send(batch: Batch) -> None:
        result = _post(endpoint, {"transactions": batch}, {"X-API-Key": args.key})
        totals["accepted"] += result["accepted"]
        totals["rejected"] += len(result["rejected"])

    def report(label: str, n: int) -> None:
        print(f"{label}  sent {n:4d}  accepted so far {totals['accepted']}", flush=True)

    try:
        summary = run(rows, send, time.sleep, args.minutes, args.speed, report=report)
    except urllib.error.HTTPError as e:
        print(f"The API refused the payments ({e.code}). Check --url and --key.", file=sys.stderr)
        return 2
    except urllib.error.URLError:
        print(f"Cannot reach {args.url}. Is the API running?", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Stopped.")
        return 130
    print(f"Done: {summary['payments']} payments in {summary['slots']} slots, {totals}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
