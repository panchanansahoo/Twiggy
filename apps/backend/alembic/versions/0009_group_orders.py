"""Collaborative group ordering tables."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "group_orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("host_user_id", sa.Uuid(), nullable=False),
        sa.Column("city_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=120), server_default="Group order", nullable=False),
        sa.Column("status", sa.String(length=16), server_default="open", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("shared_diet", sa.String(length=16), nullable=True),
        sa.Column(
            "shared_allergens",
            postgresql.ARRAY(sa.String(length=64)),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("order_budget_paise", sa.BigInteger(), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmation_token_digest", sa.String(length=64), nullable=True),
        sa.Column("confirmation_terms_digest", sa.String(length=64), nullable=True),
        sa.Column("confirmation_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("confirmation_created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmation_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("challenge_digest", sa.String(length=64), nullable=True),
        sa.Column("challenge_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("additional_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("placed_order_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "status IN ('open','locked','ordered','closed')", name="ck_group_orders_status"
        ),
        sa.CheckConstraint("version > 0", name="ck_group_orders_version"),
        sa.CheckConstraint("order_budget_paise >= 0", name="ck_group_orders_budget"),
        sa.CheckConstraint(
            "shared_diet IN ('veg','jain','eggetarian','nonveg')",
            name="ck_group_orders_shared_diet",
        ),
        sa.CheckConstraint(
            "(status = 'ordered') = (placed_order_id IS NOT NULL)",
            name="ck_group_orders_placed_order",
        ),
        sa.CheckConstraint(
            "(challenge_digest IS NULL AND challenge_expires_at IS NULL) OR "
            "(challenge_digest IS NOT NULL AND challenge_expires_at IS NOT NULL "
            "AND confirmed_at IS NOT NULL AND confirmation_expires_at IS NOT NULL "
            "AND challenge_expires_at > confirmed_at "
            "AND challenge_expires_at <= confirmation_expires_at)",
            name="ck_group_orders_challenge",
        ),
        sa.ForeignKeyConstraint(["city_id"], ["cities.id"], name="fk_group_orders_city_id_cities"),
        sa.ForeignKeyConstraint(
            ["host_user_id"], ["users.id"], name="fk_group_orders_host_user_id_users"
        ),
        sa.ForeignKeyConstraint(
            ["placed_order_id"], ["orders.id"], name="fk_group_orders_placed_order_id_orders"
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
            name="fk_group_orders_restaurant_id_restaurants",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_group_orders"),
        sa.UniqueConstraint("challenge_digest", name="uq_group_orders_challenge_digest"),
        sa.UniqueConstraint(
            "confirmation_token_digest", name="uq_group_orders_confirmation_token_digest"
        ),
        sa.UniqueConstraint("placed_order_id", name="uq_group_orders_placed_order_id"),
    )
    op.create_index("ix_group_orders_host_user_id", "group_orders", ["host_user_id"], unique=False)
    op.create_index(
        "ix_group_orders_restaurant_id", "group_orders", ["restaurant_id"], unique=False
    )

    op.create_table(
        "group_members",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("display_name", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("role IN ('host','participant')", name="ck_group_members_role"),
        sa.CheckConstraint("status IN ('active','removed')", name="ck_group_members_status"),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["group_orders.id"],
            name="fk_group_members_group_id_group_orders",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_group_members_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_group_members"),
        sa.UniqueConstraint("group_id", "user_id", name="uq_group_members_group_id_user_id"),
        sa.UniqueConstraint("id", "group_id", name="uq_group_members_id_group_id"),
    )
    op.create_index("ix_group_members_group_id", "group_members", ["group_id"], unique=False)
    op.create_index("ix_group_members_user_id", "group_members", ["user_id"], unique=False)
    op.create_index(
        "uq_group_host_member",
        "group_members",
        ["group_id"],
        unique=True,
        postgresql_where=sa.text("role = 'host'"),
    )

    op.create_table(
        "group_invites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("max_uses", sa.Integer(), nullable=True),
        sa.Column("use_count", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint("max_uses IS NULL OR max_uses > 0", name="ck_group_invites_max_uses"),
        sa.CheckConstraint("use_count >= 0", name="ck_group_invites_use_count"),
        sa.CheckConstraint(
            "max_uses IS NULL OR use_count <= max_uses", name="ck_group_invites_within_limit"
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_group_invites_expiry"),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_group_invites_created_by_users"
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["group_orders.id"],
            name="fk_group_invites_group_id_group_orders",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_group_invites"),
        sa.UniqueConstraint("token_digest", name="uq_group_invites_token_digest"),
    )
    op.create_index("ix_group_invites_expires_at", "group_invites", ["expires_at"], unique=False)
    op.create_index("ix_group_invites_group_id", "group_invites", ["group_id"], unique=False)

    op.create_table(
        "group_cart_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_group_cart_items_quantity"),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            name="fk_group_cart_items_dish_id_dishes",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["group_orders.id"],
            name="fk_group_cart_items_group_id_group_orders",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["member_id", "group_id"],
            ["group_members.id", "group_members.group_id"],
            name="fk_group_cart_items_member_id_group_members",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
            name="fk_group_cart_items_restaurant_id_restaurants",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_group_cart_items_user_id_users"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_group_cart_items"),
        sa.UniqueConstraint(
            "group_id",
            "member_id",
            "dish_id",
            name="uq_group_cart_items_group_id_member_id_dish_id",
        ),
    )
    op.create_index("ix_group_cart_items_dish_id", "group_cart_items", ["dish_id"], unique=False)
    op.create_index("ix_group_cart_items_group_id", "group_cart_items", ["group_id"], unique=False)
    op.create_index("ix_group_cart_items_user_id", "group_cart_items", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_group_cart_items_user_id", table_name="group_cart_items")
    op.drop_index("ix_group_cart_items_group_id", table_name="group_cart_items")
    op.drop_index("ix_group_cart_items_dish_id", table_name="group_cart_items")
    op.drop_table("group_cart_items")
    op.drop_index("ix_group_invites_group_id", table_name="group_invites")
    op.drop_index("ix_group_invites_expires_at", table_name="group_invites")
    op.drop_table("group_invites")
    op.drop_index("uq_group_host_member", table_name="group_members")
    op.drop_index("ix_group_members_user_id", table_name="group_members")
    op.drop_index("ix_group_members_group_id", table_name="group_members")
    op.drop_table("group_members")
    op.drop_index("ix_group_orders_restaurant_id", table_name="group_orders")
    op.drop_index("ix_group_orders_host_user_id", table_name="group_orders")
    op.drop_table("group_orders")
