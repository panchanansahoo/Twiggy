"""Opaque approvals, replay outcomes and per-dish operational availability."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None
CONFIRMATIONS = "checkout_confirmations"


def upgrade() -> None:
    op.add_column(
        "dishes", sa.Column("is_available", sa.Boolean(), nullable=False, server_default="true")
    )
    op.add_column(CONFIRMATIONS, sa.Column("snapshot", JSONB()))
    op.add_column(CONFIRMATIONS, sa.Column("invalidated_at", sa.DateTime(timezone=True)))
    op.add_column(CONFIRMATIONS, sa.Column("challenge_digest", sa.String(64)))
    op.add_column(CONFIRMATIONS, sa.Column("challenge_expires_at", sa.DateTime(timezone=True)))
    op.create_unique_constraint(
        op.f("uq_checkout_confirmations_id_user_id"), CONFIRMATIONS, ["id", "user_id"]
    )
    op.create_unique_constraint(
        op.f("uq_checkout_confirmations_challenge_digest"), CONFIRMATIONS, ["challenge_digest"]
    )
    op.create_check_constraint(
        op.f("ck_checkout_confirmations_terminal"),
        CONFIRMATIONS,
        "invalidated_at IS NULL OR consumed_at IS NULL",
    )
    op.create_check_constraint(
        op.f("ck_checkout_confirmations_challenge"),
        CONFIRMATIONS,
        """(challenge_digest IS NULL AND challenge_expires_at IS NULL) OR
           (challenge_digest IS NOT NULL AND challenge_expires_at IS NOT NULL
             AND total_paise > 200000 AND confirmed_at IS NOT NULL
             AND challenge_expires_at > confirmed_at AND challenge_expires_at <= expires_at
             AND (additional_confirmed_at IS NULL OR
                  additional_confirmed_at < challenge_expires_at))""",
    )
    op.create_table(
        "checkout_requests",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("confirmation_id", sa.Uuid(), nullable=False),
        sa.Column("key_digest", sa.String(64), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.UniqueConstraint("user_id", "key_digest"),
        sa.ForeignKeyConstraint(
            ["confirmation_id", "user_id"],
            ["checkout_confirmations.id", "checkout_confirmations.user_id"],
            name="fk_checkout_requests_owner",
        ),
        sa.CheckConstraint(
            "outcome IN ('preview','challenge','placed','declined')", name="outcome"
        ),
    )


def downgrade() -> None:
    op.drop_table("checkout_requests")
    for name in ("challenge", "terminal"):
        op.drop_constraint(op.f("ck_checkout_confirmations_" + name), CONFIRMATIONS, type_="check")
    for name in ("challenge_digest", "id_user_id"):
        op.drop_constraint(op.f("uq_checkout_confirmations_" + name), CONFIRMATIONS, type_="unique")
    for name in ("challenge_expires_at", "challenge_digest", "invalidated_at", "snapshot"):
        op.drop_column(CONFIRMATIONS, name)
    op.drop_column("dishes", "is_available")
