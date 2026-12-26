"""Idempotency ledger for collaborative group checkout placement."""

import sqlalchemy as sa

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "group_checkout_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("key_digest", sa.String(length=64), nullable=False),
        sa.Column("request_digest", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('challenge','placed','declined')",
            name="ck_group_checkout_requests_outcome",
        ),
        sa.CheckConstraint(
            "(outcome = 'placed') = (order_id IS NOT NULL)",
            name="ck_group_checkout_requests_order",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["group_orders.id"],
            name="fk_group_checkout_requests_group_id_group_orders",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name="fk_group_checkout_requests_order_id_orders",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_group_checkout_requests_user_id_users",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_group_checkout_requests"),
        sa.UniqueConstraint(
            "group_id",
            "user_id",
            "key_digest",
            name="uq_group_checkout_requests_group_id_user_id_key_digest",
        ),
    )
    op.create_index(
        "ix_group_checkout_requests_group_id",
        "group_checkout_requests",
        ["group_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_group_checkout_requests_group_id", table_name="group_checkout_requests")
    op.drop_table("group_checkout_requests")
