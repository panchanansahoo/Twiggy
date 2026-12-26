"""Checkpoint agent conversations and protect pending checkout capabilities."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table, field in (("conversations", "checkpoint"), ("messages", "payload")):
        op.add_column(table, sa.Column(field, JSONB, nullable=False, server_default="{}"))
    op.add_column("conversations", sa.Column("sealed_approval", sa.LargeBinary()))
    op.add_column("conversations", sa.Column("claim", sa.Uuid()))
    op.add_column(
        "conversations",
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_column("messages", "payload")
    for field in ("updated_at", "claim", "sealed_approval", "checkpoint"):
        op.drop_column("conversations", field)
