"""Persist order restrictions and distinguish declared empty from missing safety metadata."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing rows stay unknown until the validated catalog is re-seeded.
    op.add_column("dishes", sa.Column("declared_allergen_count", sa.Integer()))
    op.create_check_constraint(
        op.f("ck_dishes_allergen_count"), "dishes", "declared_allergen_count >= 0"
    )
    op.add_column("carts", sa.Column("extra_diet", sa.String(16)))
    op.add_column(
        "carts",
        sa.Column("extra_allergens", ARRAY(sa.String(64)), nullable=False, server_default="{}"),
    )
    op.add_column("carts", sa.Column("default_approval_digest", sa.String(64)))
    op.create_check_constraint(
        op.f("ck_carts_extra_diet"), "carts", "extra_diet IN ('veg','jain','eggetarian','nonveg')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_carts_extra_diet"), "carts", type_="check")
    op.drop_column("carts", "default_approval_digest")
    op.drop_column("carts", "extra_allergens")
    op.drop_column("carts", "extra_diet")
    op.drop_constraint(op.f("ck_dishes_allergen_count"), "dishes", type_="check")
    op.drop_column("dishes", "declared_allergen_count")
