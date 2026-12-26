"""Explicit preferences and the completed-order inference boundary."""

import sqlalchemy as sa

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles", sa.Column("preferred_spice_level", sa.Integer()))
    op.add_column("user_profiles", sa.Column("preferred_cuisine", sa.String(80)))
    op.add_column("user_profiles", sa.Column("preferred_restaurant", sa.String(4)))
    op.add_column("user_profiles", sa.Column("inference_since", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "preferred_spice", "user_profiles", "preferred_spice_level BETWEEN 0 AND 5"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_user_profiles_preferred_spice"), "user_profiles", type_="check")
    for name in (
        "inference_since",
        "preferred_restaurant",
        "preferred_cuisine",
        "preferred_spice_level",
    ):
        op.drop_column("user_profiles", name)
