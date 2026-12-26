from pathlib import Path

from alembic.config import Config
from sqlalchemy import Connection

from alembic import command


def migrate(connection: Connection, *, down: bool = False) -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["connection"] = connection
    if down:
        command.downgrade(config, "base")
    else:
        command.upgrade(config, "head")
