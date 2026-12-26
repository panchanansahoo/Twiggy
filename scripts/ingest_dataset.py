"""Reproducible dataset verification and idempotent seeding helper.

Does not bundle or redistribute dataset files; point --source to an authorized local
copy of twiggy_genie_v1 (defaults to the repository root's twiggy_genie_v1 directory).
"""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

EXPECTED_FILES = (
    "README.md",
    "restaurants.json",
    "restaurants.csv",
    "dishes.json",
    "dishes.csv",
    "intents.json",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify and seed the Twiggy Genie v1 catalog.")
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "twiggy_genie_v1",
        help="Path to the authorized twiggy_genie_v1 directory.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Check file presence and SHA-256 hashes without modifying the database.",
    )
    args = parser.parse_args()

    source: Path = args.source
    if not source.is_dir():
        print(f"Dataset directory not found: {source}", file=sys.stderr)
        return 1

    missing = [name for name in EXPECTED_FILES if not (source / name).is_file()]
    if missing:
        print(f"Missing required dataset files: {', '.join(missing)}", file=sys.stderr)
        return 1

    for name in EXPECTED_FILES:
        print(f"{sha256(source / name)}  {name}")

    if args.verify_only:
        return 0

    backend = Path(__file__).resolve().parents[1] / "apps" / "backend"
    for cmd in (
        ["uv", "run", "alembic", "upgrade", "head"],
        ["uv", "run", "python", "-m", "app.dataset", "validate"],
        ["uv", "run", "python", "-m", "app.dataset", "seed"],
        ["uv", "run", "python", "-m", "app.dataset", "stats"],
    ):
        result = subprocess.run(cmd, cwd=backend, check=False)
        if result.returncode != 0:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
