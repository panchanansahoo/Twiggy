"""Pin search_path on reject_manual_history trigger function."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER FUNCTION reject_manual_history() SET search_path FROM CURRENT")


def downgrade() -> None:
    op.execute("ALTER FUNCTION reject_manual_history() RESET search_path")
