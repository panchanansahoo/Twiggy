"""Create local configuration once without echoing or replacing credentials."""

import secrets
from pathlib import Path


def setup(root: Path) -> None:
    template = (root / ".env.example").read_text(encoding="utf-8")
    config = template.replace(
        "POSTGRES_PASSWORD=\n", f"POSTGRES_PASSWORD={secrets.token_hex(24)}\n"
    )
    if config == template:
        raise ValueError("Expected a blank POSTGRES_PASSWORD in .env.example")
    signing_key = secrets.token_hex(32)
    config = config.replace("JWT_SECRET=\n", f"JWT_SECRET={signing_key}\n")
    target = root / ".env"
    try:
        target.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        if target.is_symlink() or not target.is_file():
            raise ValueError("Expected a regular .env file") from None
        lines = target.read_text(encoding="utf-8").splitlines()
        if not any(line.partition("=")[0].strip() == "JWT_SECRET" for line in lines):
            with target.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(f"\nJWT_SECRET={signing_key}\n")
            print("Added a signing key to the existing .env.")
        else:
            print("Existing .env left unchanged.")
        return
    target.write_text(config, encoding="utf-8", newline="\n")
    print("Created .env for local development.")


if __name__ == "__main__":
    setup(Path(__file__).resolve().parents[1])
