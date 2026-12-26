"""identity and session security

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-24 19:19:59.474339

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "rate_windows",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("window", sa.BigInteger(), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_rate_windows")),
    )
    op.create_index(op.f("ix_rate_windows_window"), "rate_windows", ["window"], unique=False)
    op.create_table(
        "auth_sessions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("generation", sa.Integer(), server_default="1", nullable=False),
        sa.Column("refresh_digest", sa.String(length=64), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_auth_sessions_valid_lifetime")),
        sa.CheckConstraint("generation > 0", name=op.f("ck_auth_sessions_generation")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_auth_sessions_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_sessions")),
        sa.UniqueConstraint("refresh_digest", name=op.f("uq_auth_sessions_refresh_digest")),
    )
    op.create_index(
        op.f("ix_auth_sessions_expires_at"), "auth_sessions", ["expires_at"], unique=False
    )
    op.create_index(op.f("ix_auth_sessions_user_id"), "auth_sessions", ["user_id"], unique=False)
    op.add_column(
        "addresses", sa.Column("is_default", sa.Boolean(), server_default="false", nullable=False)
    )
    op.alter_column(
        "addresses", "lat", existing_type=sa.NUMERIC(precision=10, scale=7), nullable=True
    )
    op.alter_column(
        "addresses", "lng", existing_type=sa.NUMERIC(precision=10, scale=7), nullable=True
    )
    op.create_index(
        "uq_default_address_per_user",
        "addresses",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    op.add_column(
        "user_profiles",
        sa.Column("name", sa.String(length=100), server_default="Twiggy user", nullable=False),
    )
    op.add_column(
        "users", sa.Column("is_evaluation", sa.Boolean(), server_default="true", nullable=False)
    )
    op.add_column("users", sa.Column("email", sa.String(length=254), nullable=True))
    op.add_column("users", sa.Column("password_hash", sa.String(), nullable=True))
    op.create_unique_constraint(op.f("uq_users_email"), "users", ["email"])

    op.create_check_constraint(
        op.f("ck_addresses_coordinate_pair"), "addresses", "(lat IS NULL) = (lng IS NULL)"
    )
    op.create_check_constraint(
        op.f("ck_users_account_credentials"),
        "users",
        """
        (is_evaluation AND email IS NULL AND password_hash IS NULL) OR
        (NOT is_evaluation AND email IS NOT NULL AND password_hash IS NOT NULL
          AND email = lower(email) AND btrim(email) <> '')
    """,
    )


def downgrade() -> None:
    """Restore the previous schema. Refuse to invent previously required coordinates."""
    op.drop_constraint(op.f("ck_users_account_credentials"), "users", type_="check")
    op.drop_constraint(op.f("ck_addresses_coordinate_pair"), "addresses", type_="check")
    op.drop_constraint(op.f("uq_users_email"), "users", type_="unique")
    op.drop_column("users", "password_hash")
    op.drop_column("users", "email")
    op.drop_column("users", "is_evaluation")
    op.drop_column("user_profiles", "name")
    op.drop_index(
        "uq_default_address_per_user",
        table_name="addresses",
        postgresql_where=sa.text("is_default"),
    )
    op.alter_column(
        "addresses", "lng", existing_type=sa.NUMERIC(precision=10, scale=7), nullable=False
    )
    op.alter_column(
        "addresses", "lat", existing_type=sa.NUMERIC(precision=10, scale=7), nullable=False
    )
    op.drop_column("addresses", "is_default")
    op.drop_index(op.f("ix_auth_sessions_user_id"), table_name="auth_sessions")
    op.drop_index(op.f("ix_auth_sessions_expires_at"), table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index(op.f("ix_rate_windows_window"), table_name="rate_windows")
    op.drop_table("rate_windows")
