"""From the repo root, uv run python -m evals.run_evals --all."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from evals import ROOT

RESULTS = ROOT / "evals/results"


def revision():
    """Record the tested code without collecting paths, credentials or remotes."""

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL, timeout=5, text=True
        ).strip()

    try:
        return {
            "commit": git("rev-parse", "--verify", "HEAD"),
            "dirty": bool(git("status", "--porcelain", "--", "apps", "evals", ":!evals/results")),
        }
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "dirty": None}


def select(cases, args):
    if args.failed_only:
        for result in sorted(RESULTS.glob("*/results.json"), reverse=True):
            info = json.loads((result.parent / "summary.json").read_text("utf8"))
            if info["mode"] == args.mode:
                failed = {
                    r["intent_id"]
                    for r in json.loads(result.read_text("utf8"))
                    if not r["task_success"]
                }
                return [c for c in cases if c["id"] in failed]
        raise SystemExit("No previous run in this mode")
    if args.intent_id is not None:
        chosen = [c for c in cases if c["id"] == args.intent_id]
        if not chosen:
            raise SystemExit("Unknown intent ID")
        return chosen
    if args.limit is not None and not 1 <= args.limit <= len(cases):
        raise SystemExit("Invalid limit")
    return cases[: args.limit]


def main():
    from app.agent.provider import ToolModel
    from app.core.config import Settings

    from evals.dataset_loader import hashes, load
    from evals.pricing import rates_for
    from evals.report import save
    from evals.runner import run

    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true")
    group.add_argument("--failed-only", action="store_true")
    group.add_argument("--intent-id", type=int)
    group.add_argument("--limit", type=int)
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--pricing", type=Path, default=ROOT / "evals/fixtures/pricing.json")
    parser.add_argument("--delay", type=float, default=6.0, help="Seconds between live cases")
    args = parser.parse_args()
    config = Settings()
    if config.app_env == "production" or config.database_url.host not in (
        "127.0.0.1",
        "localhost",
    ):
        parser.error("Use the local development or test PostgreSQL server")
    live = args.mode == "live"
    model = ToolModel(config)
    if live and model.name != "ollama" and not model.key.get_secret_value().strip():
        parser.error("Live mode needs the selected provider credential")
    cases, catalog = load()
    selected = select(cases, args)
    if not selected:
        print("No failures to rerun")
        return
    rates = rates_for(model.name, model.model, args.pricing) if live else None
    started = datetime.now(UTC)
    folder = RESULTS / (started.strftime("%Y%m%dT%H%M%S%fZ") + "-" + args.mode)
    metadata = {
        "started_utc": started.isoformat(),
        "revision": revision(),
        "mode": args.mode,
        "provider": model.name if live else None,
        "model": model.model if live else "deterministic English rules",
        "pricing_usd_per_million": rates,
        "dataset_sha256": hashes(),
        "travel_speed_kmh": config.travel_speed_kmh,
        "delivery_fee_paise": config.delivery_fee_paise,
        "clock": "real Asia/Kolkata opening hours",
        "live_delay_seconds": args.delay if live else None,
        "version": "1.0.0",
    }
    rows, traces = asyncio.run(run(selected, catalog, config, live, rates, args.delay))
    summary = save(folder, rows, traces, metadata)
    print(folder, summary["passed_cases"], "/", len(rows))
    if live and not any(r["input_tokens"] is not None for r in rows):
        raise SystemExit("No verified live usage. See failure evidence.")


if __name__ == "__main__":
    if (
        not os.getenv("TWIGGY_EVAL_ENV")
        and Path(sys.prefix).resolve() != (ROOT / "apps/backend/.venv").resolve()
    ):
        raise SystemExit(
            subprocess.call(
                [
                    "uv",
                    "run",
                    "--project",
                    str(ROOT / "apps/backend"),
                    "--locked",
                    "python",
                    "-m",
                    "evals.run_evals",
                    *sys.argv[1:],
                ],
                env={**os.environ, "TWIGGY_EVAL_ENV": "1"},
            )
        )
    main()
