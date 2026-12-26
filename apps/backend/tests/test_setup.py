import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_local_setup_preserves_credentials(tmp_path: Path) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    script = shutil.copy(ROOT / "scripts" / "setup_env.py", scripts)
    shutil.copy(ROOT / ".env.example", tmp_path)
    command = [sys.executable, "-I", script]
    first = subprocess.run(command, check=True, capture_output=True, text=True)
    env = tmp_path / ".env"
    contents = env.read_text(encoding="utf-8")
    match = re.search(r"^POSTGRES_PASSWORD=([a-f0-9]{48})$", contents, re.MULTILINE)
    assert match is not None
    assert match.group(1) not in first.stdout + first.stderr
    subprocess.run(command, check=True, capture_output=True)
    assert env.read_text(encoding="utf-8") == contents


def test_upgrade_adds_one_key_without_rotating_password(tmp_path: Path) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    script = shutil.copy(ROOT / "scripts" / "setup_env.py", scripts)
    shutil.copy(ROOT / ".env.example", tmp_path)
    env = tmp_path / ".env"
    original = "POSTGRES_PASSWORD=test-only\nLOG_LEVEL=INFO"
    env.write_text(original, encoding="utf-8")
    command = [sys.executable, "-I", script]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    upgraded = env.read_text(encoding="utf-8")
    assert upgraded.startswith(original + "\n")
    key = re.search(r"^JWT_SECRET=([a-f0-9]{64})$", upgraded, re.MULTILINE)
    assert key and key.group(1) not in result.stdout + result.stderr
    subprocess.run(command, check=True, capture_output=True)
    assert env.read_text(encoding="utf-8") == upgraded
