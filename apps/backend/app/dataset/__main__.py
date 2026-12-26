"""Run with python -m app.dataset from apps/backend."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from app.core.config import Settings
from app.dataset.store import reset_development, seed, statistics
from app.dataset.validation import DEFAULT_SOURCE, validate
from app.db.session import Database


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Twiggy catalog administration")
    commands = parser.add_subparsers(dest="command", required=True)
    for operation in ("validate", "seed"):
        command = commands.add_parser(operation)
        command.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
        command.add_argument("--report", type=Path, help="Write a JSON validation report")
    commands.add_parser("stats")
    reset = commands.add_parser("reset", help="Empty all Twiggy tables in a local development DB")
    reset.add_argument("--confirm", required=True, metavar="DATABASE_NAME")
    return parser.parse_args()


async def run(args: argparse.Namespace) -> int:
    data = None
    if args.command in {"validate", "seed"}:
        data = validate(args.source)
        report = json.dumps(data.report(), indent=2)
        if data.errors or args.command == "validate":
            print(report)
        if args.report:
            target = args.report.resolve()
            if (
                target.suffix != ".json"
                or target.is_relative_to(args.source.resolve())
                or target.is_relative_to(DEFAULT_SOURCE.resolve())
            ):
                raise ValueError("report must be a JSON file outside the source directory")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(report + "\n", encoding="utf-8")
        if data.errors:
            return 1
        if args.command == "validate":
            return 0

    settings = Settings()
    db = Database(settings)
    try:
        async with db.sessions() as session:
            if args.command == "reset":
                await reset_development(session, settings, args.confirm)
            elif data is not None:
                await seed(session, data)
            print(json.dumps(await statistics(session), indent=2))
    finally:
        await db.close()
    return 0


def main() -> int:
    try:
        return asyncio.run(run(parse_args()))
    except Exception as exc:
        # Database exceptions can carry credentials or untrusted values.
        print(
            f"Command failed ({type(exc).__name__}). Check settings, migration and paths.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
