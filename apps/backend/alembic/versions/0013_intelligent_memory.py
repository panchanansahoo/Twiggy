"""Owner-scoped soft memories and sanitized conversation summaries."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_memories",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=24), nullable=False),
        sa.Column("polarity", sa.String(length=16), nullable=False),
        sa.Column("canonical_key", sa.String(length=80), nullable=False),
        sa.Column("display_text", sa.String(length=240), nullable=False),
        sa.Column("meal", sa.String(length=16), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("pinned", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("confidence", sa.Float(), server_default="1.0", nullable=False),
        sa.Column("evidence_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("source_conversation_id", sa.Uuid(), nullable=True),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("vector_status", sa.String(length=16), server_default="none", nullable=False),
        sa.Column("embedding_model", sa.String(length=100), nullable=True),
        sa.CheckConstraint(
            "category IN ('like','dislike','cuisine','spice','restaurant',"
            "'dish','meal_habit','note')",
            name=op.f("ck_user_memories_category"),
        ),
        sa.CheckConstraint(
            "polarity IN ('positive','negative','neutral')",
            name=op.f("ck_user_memories_polarity"),
        ),
        sa.CheckConstraint(
            "meal IN ('breakfast','lunch','dinner','late')",
            name=op.f("ck_user_memories_meal"),
        ),
        sa.CheckConstraint(
            "source IN ('explicit','inferred')",
            name=op.f("ck_user_memories_source"),
        ),
        sa.CheckConstraint(
            "confidence BETWEEN 0 AND 1",
            name=op.f("ck_user_memories_confidence"),
        ),
        sa.CheckConstraint("evidence_count > 0", name=op.f("ck_user_memories_evidence_count")),
        sa.CheckConstraint(
            "btrim(canonical_key) <> ''", name=op.f("ck_user_memories_canonical_key")
        ),
        sa.CheckConstraint("btrim(display_text) <> ''", name=op.f("ck_user_memories_display_text")),
        sa.CheckConstraint(
            "vector_status IN ('none','pending','synced','failed')",
            name=op.f("ck_user_memories_vector_status"),
        ),
        sa.ForeignKeyConstraint(
            ["source_conversation_id"],
            ["conversations.id"],
            name=op.f("fk_user_memories_source_conversation_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_memories_user_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_memories")),
    )
    op.create_index(
        "uq_user_memories_key",
        "user_memories",
        ["user_id", "category", "canonical_key", sa.text("coalesce(meal, '')")],
        unique=True,
    )
    op.create_index(
        "ix_user_memories_user_source_seen",
        "user_memories",
        ["user_id", "source", "last_seen_at"],
        unique=False,
    )
    op.create_index(
        "ix_user_memories_vector_sync",
        "user_memories",
        ["user_id", "vector_status"],
        unique=False,
        postgresql_where=sa.text("vector_status IN ('pending','failed')"),
    )

    op.create_table(
        "conversation_summaries",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("summary_text", sa.String(length=600), nullable=False),
        sa.Column("last_intent", sa.String(length=32), nullable=False),
        sa.Column("last_cuisine", sa.String(length=80), nullable=True),
        sa.Column("last_restaurant_id", sa.String(length=4), nullable=True),
        sa.Column("last_restaurant_name", sa.String(length=120), nullable=True),
        sa.Column(
            "last_dish_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("order_placed_id", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("vector_status", sa.String(length=16), server_default="none", nullable=False),
        sa.Column("embedding_model", sa.String(length=100), nullable=True),
        sa.CheckConstraint("btrim(title) <> ''", name=op.f("ck_conversation_summaries_title")),
        sa.CheckConstraint(
            "btrim(summary_text) <> ''", name=op.f("ck_conversation_summaries_summary_text")
        ),
        sa.CheckConstraint(
            "last_restaurant_id IS NULL OR last_restaurant_id ~ '^R[0-9]{3}$'",
            name=op.f("ck_conversation_summaries_restaurant_id"),
        ),
        sa.CheckConstraint(
            "vector_status IN ('none','pending','synced','failed')",
            name=op.f("ck_conversation_summaries_vector_status"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "conversation_id"],
            ["conversations.user_id", "conversations.id"],
            name=op.f("fk_conversation_summaries_user_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_conversation_summaries_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("conversation_id", name=op.f("pk_conversation_summaries")),
    )
    op.create_index(
        "ix_conversation_summaries_user_updated",
        "conversation_summaries",
        ["user_id", "updated_at"],
        unique=False,
    )

    for table in ("user_memories", "conversation_summaries"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                    REVOKE ALL ON TABLE {table} FROM anon;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                    REVOKE ALL ON TABLE {table} FROM authenticated;
                END IF;
            END $$;
            """
        )


def downgrade() -> None:
    op.drop_index("ix_conversation_summaries_user_updated", table_name="conversation_summaries")
    op.drop_table("conversation_summaries")
    op.drop_index("ix_user_memories_vector_sync", table_name="user_memories")
    op.drop_index("ix_user_memories_user_source_seen", table_name="user_memories")
    op.drop_index("uq_user_memories_key", table_name="user_memories")
    op.drop_table("user_memories")
