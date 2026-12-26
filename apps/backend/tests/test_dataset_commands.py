import argparse
import json
import shutil
from pathlib import Path

import pytest

from app.dataset.__main__ import run
from app.dataset.validation import DEFAULT_SOURCE


async def test_validation_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "reports" / "catalog.json"
    args = argparse.Namespace(command="validate", source=DEFAULT_SOURCE, report=target)
    assert await run(args) == 0
    report = json.loads(target.read_text(encoding="utf-8"))
    assert report["valid"] and report == json.loads(capsys.readouterr().out)
    assert len(report["sha256"]) == 5


async def test_invalid_seed_exits_before_db(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = shutil.copytree(DEFAULT_SOURCE, tmp_path / "broken")
    (root / "intents.json").write_text("[]", encoding="utf-8")
    args = argparse.Namespace(command="seed", source=root, report=None)
    assert await run(args) == 1
    output = json.loads(capsys.readouterr().out)
    assert not output["valid"]
    assert output["errors"][0]["source"] == "intents.json"


async def test_report_cannot_overwrite_source(tmp_path: Path) -> None:
    root = shutil.copytree(DEFAULT_SOURCE, tmp_path / "input")
    target = root / "dishes.json"
    original = target.read_bytes()
    with pytest.raises(ValueError):
        await run(argparse.Namespace(command="validate", source=root, report=target))
    assert target.read_bytes() == original
