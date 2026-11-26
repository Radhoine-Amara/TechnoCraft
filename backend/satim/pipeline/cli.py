"""``python -m satim.pipeline {run,verify,calibrate,experiments,stress}``.

Exit codes: 0 ok · 1 failure / SHA mismatch · 2 input schema error.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import tempfile
from pathlib import Path

from satim.config import ConfigError, Settings
from satim.pipeline.ingest import SchemaError


def _settings(args: argparse.Namespace) -> Settings:
    overrides = {"raw_dir": Path(args.raw_dir).resolve()} if args.raw_dir else {}
    return Settings(**overrides)


def cmd_run(s: Settings) -> int:
    from satim.pipeline.run import run_pipeline

    r = run_pipeline(s)
    m = r.metrics
    print(f"run {r.run_id}: {r.status}")
    print(f"  submission      {r.submission_path} (sha256 {r.submission_sha256[:16]}…)")
    print(f"  threshold S*    {r.threshold}")
    print(
        f"  test flags      {r.n_anomalies_test} merchant-days ({100 * m['flag_rate_test']:.1f}% "
        f"vs {100 * m['flag_rate_train']:.1f}% on train)"
    )
    print(
        f"  train episodes  {m['episodes_detected']} of {m['n_true_episodes']} found; "
        f"episode precision {m['episode_precision_overlap']:.2f} (overlap) / "
        f"{m['episode_precision_strict']:.2f} (strict)"
    )
    print(
        f"  train days      precision {m['precision']:.2f}, recall {m['recall']:.2f}, "
        f"FPR {100 * m['fpr']:.2f}%, PR-AUC {m['pr_auc']:.3f}"
    )
    return 0


def cmd_verify(s: Settings) -> int:
    from satim.pipeline.run import run_pipeline

    sha_file = s.submission_path.with_suffix(".sha256")
    if not sha_file.is_file():
        print(f"no reference checksum at {sha_file}; run the pipeline first", file=sys.stderr)
        return 1
    expected = sha_file.read_text(encoding="utf-8").split()[0]
    with tempfile.TemporaryDirectory() as tmp:
        t = s.model_copy(update={"outputs_dir": Path(tmp), "db_path": Path(tmp) / "verify.duckdb"})
        got = run_pipeline(t, write_db=False).submission_sha256
    ok = got == expected
    print(f"{'MATCH' if ok else 'MISMATCH'}: expected {expected}, got {got}")
    return 0 if ok else 1


def cmd_calibrate(s: Settings) -> int:
    from satim.pipeline.detector import run_detector
    from satim.pipeline.run import prepare
    from satim.pipeline.scoring import calibrate_threshold

    p = prepare(s)
    cfg = p.configs["detection"]
    cal = calibrate_threshold(run_detector(p.daily, cfg, p.channels), cfg)
    s.reports_dir.mkdir(parents=True, exist_ok=True)
    (s.reports_dir / "calibration.json").write_text(
        json.dumps(cal.__dict__, indent=2), encoding="utf-8"
    )
    current = cfg["scoring"]["threshold_surprise"]
    print(
        f"recommended S* = {cal.threshold} "
        f"(FPR {100 * cal.achieved_fpr:.2f}% = {cal.n_false_positive} "
        f"of {cal.n_normal} normal days; target {100 * cal.target_fpr:.2f}%)"
    )
    print(
        f"configured  S* = {current}"
        + (
            ""
            if current == cal.threshold
            else "  <- differs: edit config/detection.yaml deliberately"
        )
    )
    return 0


def cmd_experiments(s: Settings) -> int:
    from satim.pipeline.experiments import experiments_markdown, run_experiments
    from satim.pipeline.run import prepare

    p = prepare(s)
    rows = run_experiments(p.daily, p.configs["detection"], p.channels)
    md = experiments_markdown(rows)
    s.reports_dir.mkdir(parents=True, exist_ok=True)
    (s.reports_dir / "experiments.json").write_text(
        json.dumps(rows, indent=2, default=str), encoding="utf-8"
    )
    (s.reports_dir / "experiments.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


def cmd_stress(s: Settings) -> int:
    from satim.pipeline.run import prepare
    from satim.pipeline.stress import run_stress_tests, stress_markdown

    p = prepare(s)
    rows = run_stress_tests(p.daily, p.configs["detection"], p.channels, seed=s.seed)
    md = stress_markdown(rows)
    s.reports_dir.mkdir(parents=True, exist_ok=True)
    (s.reports_dir / "stress.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


COMMANDS = {
    "run": cmd_run,
    "verify": cmd_verify,
    "calibrate": cmd_calibrate,
    "experiments": cmd_experiments,
    "stress": cmd_stress,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m satim.pipeline")
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("--raw-dir", help="directory holding the 4 official CSVs")
    parser.add_argument("-v", "--verbose", action="store_true", help="log per-stage JSON timings")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s"
    )
    try:
        return COMMANDS[args.command](_settings(args))
    except SchemaError as e:
        print(f"input error: {e}", file=sys.stderr)
        return 2
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 1
