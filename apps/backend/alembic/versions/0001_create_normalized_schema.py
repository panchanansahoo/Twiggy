"""create normalized schema

Revision ID: 0001
Revises:
Create Date: 2026-12-24 19:04:57.318215

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "allergens",
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("code ~ '^[a-z][a-z0-9_]*$'", name=op.f("ck_allergens_canonical_code")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_allergens")),
        sa.UniqueConstraint("code", name=op.f("uq_allergens_code")),
    )
    op.create_table(
        "cities",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default="Asia/Kolkata", nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cities")),
        sa.UniqueConstraint("name", name=op.f("uq_cities_name")),
    )
    op.create_table(
        "cuisines",
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cuisines")),
        sa.UniqueConstraint("code", name=op.f("uq_cuisines_code")),
    )
    op.create_table(
        "diets",
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_diets")),
        sa.UniqueConstraint("code", name=op.f("uq_diets_code")),
    )
    op.create_table(
        "source_files",
        sa.Column("filename", sa.String(length=80), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sha256 ~ '^[a-f0-9]{64}$'", name=op.f("ck_source_files_digest")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_files")),
        sa.UniqueConstraint("filename", "sha256", name=op.f("uq_source_files_filename_sha256")),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    op.create_table(
        "addresses",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("city_id", sa.Uuid(), nullable=False),
        sa.Column("address_line", sa.String(length=500), nullable=False),
        sa.Column("lat", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("lng", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(address_line) <> ''", name=op.f("ck_addresses_nonempty")),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name=op.f("ck_addresses_location"),
        ),
        sa.ForeignKeyConstraint(["city_id"], ["cities.id"], name=op.f("fk_addresses_city_id")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_addresses_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_addresses")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_addresses_user_id_id")),
    )
    op.create_table(
        "conversations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_conversations_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_conversations_user_id_id")),
    )
    op.create_index(
        "ix_conversations_user_time", "conversations", ["user_id", "created_at"], unique=False
    )
    op.create_table(
        "restaurants",
        sa.Column("source_id", sa.String(length=4), nullable=False),
        sa.Column("source_file_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("city_id", sa.Uuid(), nullable=False),
        sa.Column("cuisine_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("lat", sa.Numeric(precision=8, scale=5), nullable=False),
        sa.Column("lng", sa.Numeric(precision=8, scale=5), nullable=False),
        sa.Column("rating", sa.Numeric(precision=2, scale=1), nullable=False),
        sa.Column("opens_at", sa.Time(), nullable=False),
        sa.Column("closes_at", sa.Time(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(name) <> ''", name=op.f("ck_restaurants_name")),
        sa.CheckConstraint("source_id ~ '^R[0-9]{3}$'", name=op.f("ck_restaurants_source_id")),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name=op.f("ck_restaurants_location"),
        ),
        sa.CheckConstraint("opens_at <> closes_at", name=op.f("ck_restaurants_hours")),
        sa.CheckConstraint("price_band BETWEEN 1 AND 4", name=op.f("ck_restaurants_price_band")),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name=op.f("ck_restaurants_rating")),
        sa.ForeignKeyConstraint(["city_id"], ["cities.id"], name=op.f("fk_restaurants_city_id")),
        sa.ForeignKeyConstraint(
            ["cuisine_id"], ["cuisines.id"], name=op.f("fk_restaurants_cuisine_id")
        ),
        sa.ForeignKeyConstraint(
            ["source_file_id"], ["source_files.id"], name=op.f("fk_restaurants_source_file_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restaurants")),
        sa.UniqueConstraint("source_id", name=op.f("uq_restaurants_source_id")),
    )
    op.create_index(op.f("ix_restaurants_cuisine_id"), "restaurants", ["cuisine_id"], unique=False)
    op.create_index(
        "ix_restaurants_discovery",
        "restaurants",
        ["city_id", "is_open", "cuisine_id"],
        unique=False,
    )
    op.create_index(
        "ix_restaurants_lower_name", "restaurants", [sa.literal_column("lower(name)")], unique=False
    )
    op.create_table(
        "user_allergens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("allergen_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["allergen_id"], ["allergens.id"], name=op.f("fk_user_allergens_allergen_id")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_allergens_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "allergen_id", name=op.f("pk_user_allergens")),
    )
    op.create_index(
        op.f("ix_user_allergens_allergen_id"), "user_allergens", ["allergen_id"], unique=False
    )
    op.create_table(
        "user_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("diet_id", sa.Uuid(), nullable=False),
        sa.Column("city_id", sa.Uuid(), nullable=False),
        sa.Column("budget_paise", sa.BigInteger(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint("budget_paise >= 0", name=op.f("ck_user_profiles_budget")),
        sa.CheckConstraint("version > 0", name=op.f("ck_user_profiles_version")),
        sa.ForeignKeyConstraint(["city_id"], ["cities.id"], name=op.f("fk_user_profiles_city_id")),
        sa.ForeignKeyConstraint(["diet_id"], ["diets.id"], name=op.f("fk_user_profiles_diet_id")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_profiles_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_profiles")),
    )
    op.create_index(op.f("ix_user_profiles_city_id"), "user_profiles", ["city_id"], unique=False)
    op.create_table(
        "carts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("spend_limit_paise", sa.BigInteger(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active','ordered','abandoned')", name=op.f("ck_carts_status")
        ),
        sa.CheckConstraint("spend_limit_paise >= 0", name=op.f("ck_carts_limit")),
        sa.CheckConstraint("version > 0", name=op.f("ck_carts_version")),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_carts_restaurant_id")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_carts_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_carts")),
        sa.UniqueConstraint("id", "restaurant_id", name=op.f("uq_carts_id_restaurant_id")),
        sa.UniqueConstraint(
            "user_id", "id", "restaurant_id", name=op.f("uq_carts_user_id_id_restaurant_id")
        ),
    )
    op.create_index(
        "uq_active_cart_per_user",
        "carts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_table(
        "dishes",
        sa.Column("source_id", sa.String(length=5), nullable=False),
        sa.Column("source_file_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("veg_type", sa.String(length=16), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.Integer(), nullable=False),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Numeric(precision=2, scale=1), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name=op.f("ck_dishes_jain")),
        sa.CheckConstraint("btrim(name) <> ''", name=op.f("ck_dishes_name")),
        sa.CheckConstraint("source_id ~ '^D[0-9]{4}$'", name=op.f("ck_dishes_source_id")),
        sa.CheckConstraint("veg_type IN ('veg','egg','nonveg')", name=op.f("ck_dishes_veg_type")),
        sa.CheckConstraint("prep_minutes > 0", name=op.f("ck_dishes_prep")),
        sa.CheckConstraint("price_paise > 0", name=op.f("ck_dishes_price")),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name=op.f("ck_dishes_rating")),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5", name=op.f("ck_dishes_spice")),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_dishes_restaurant_id")
        ),
        sa.ForeignKeyConstraint(
            ["source_file_id"], ["source_files.id"], name=op.f("fk_dishes_source_file_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dishes")),
        sa.UniqueConstraint("id", "restaurant_id", name=op.f("uq_dishes_id_restaurant_id")),
        sa.UniqueConstraint("source_id", name=op.f("uq_dishes_source_id")),
    )
    op.create_index(
        "ix_dishes_lower_name", "dishes", [sa.literal_column("lower(name)")], unique=False
    )
    op.create_index(
        "ix_dishes_menu", "dishes", ["restaurant_id", "veg_type", "price_paise"], unique=False
    )
    op.create_table(
        "messages",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('user','assistant','tool','system')", name=op.f("ck_messages_role")
        ),
        sa.CheckConstraint("sequence > 0", name=op.f("ck_messages_sequence")),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_messages_conversation_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.UniqueConstraint(
            "conversation_id", "sequence", name=op.f("uq_messages_conversation_id_sequence")
        ),
    )
    op.create_table(
        "tool_call_logs",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("tool_name", sa.String(length=80), nullable=False),
        sa.Column("outcome_code", sa.String(length=64), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("duration_ms >= 0", name=op.f("ck_tool_call_logs_duration")),
        sa.ForeignKeyConstraint(
            ["user_id", "conversation_id"],
            ["conversations.user_id", "conversations.id"],
            name=op.f("fk_tool_call_logs_user_id_conversation_id"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_tool_call_logs_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_call_logs")),
    )
    op.create_index(
        op.f("ix_tool_call_logs_request_id"), "tool_call_logs", ["request_id"], unique=False
    )
    op.create_index("ix_tool_user_time", "tool_call_logs", ["user_id", "created_at"], unique=False)
    op.create_table(
        "cart_items",
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_cart_items_quantity")),
        sa.ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["carts.id", "carts.restaurant_id"],
            name=op.f("fk_cart_items_cart_id_restaurant_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            name=op.f("fk_cart_items_dish_id_restaurant_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cart_items")),
        sa.UniqueConstraint("cart_id", "dish_id", name=op.f("uq_cart_items_cart_id_dish_id")),
    )
    op.create_index(op.f("ix_cart_items_dish_id"), "cart_items", ["dish_id"], unique=False)
    op.create_table(
        "checkout_confirmations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("address_id", sa.Uuid(), nullable=False),
        sa.Column("cart_version", sa.Integer(), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("terms_digest", sa.String(length=64), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("additional_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "additional_confirmed_at IS NULL OR "
            "(confirmed_at IS NOT NULL AND additional_confirmed_at > confirmed_at "
            "AND additional_confirmed_at < expires_at)",
            name=op.f("ck_checkout_confirmations_second"),
        ),
        sa.CheckConstraint(
            "cart_version > 0 AND total_paise > 0", name=op.f("ck_checkout_confirmations_terms")
        ),
        sa.CheckConstraint(
            "confirmed_at >= created_at AND confirmed_at < expires_at",
            name=op.f("ck_checkout_confirmations_first"),
        ),
        sa.CheckConstraint(
            "consumed_at IS NULL OR "
            "(confirmed_at IS NOT NULL AND consumed_at >= confirmed_at "
            "AND consumed_at < expires_at "
            "AND (total_paise <= 200000 OR additional_confirmed_at IS NOT NULL) "
            "AND (additional_confirmed_at IS NULL OR consumed_at >= additional_confirmed_at))",
            name=op.f("ck_checkout_confirmations_consumption"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_checkout_confirmations_expiry")
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "address_id"],
            ["addresses.user_id", "addresses.id"],
            name=op.f("fk_checkout_confirmations_user_id_address_id"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "cart_id", "restaurant_id"],
            ["carts.user_id", "carts.id", "carts.restaurant_id"],
            name=op.f("fk_checkout_confirmations_user_id_cart_id_restaurant_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checkout_confirmations")),
        sa.UniqueConstraint(
            "id",
            "user_id",
            "restaurant_id",
            "total_paise",
            name=op.f("uq_checkout_confirmations_id_user_id_restaurant_id_total_paise"),
        ),
        sa.UniqueConstraint("token_digest", name=op.f("uq_checkout_confirmations_token_digest")),
    )
    op.create_index(
        op.f("ix_checkout_confirmations_expires_at"),
        "checkout_confirmations",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_confirmations_cart_version",
        "checkout_confirmations",
        ["cart_id", "cart_version"],
        unique=False,
    )
    op.create_table(
        "dish_allergens",
        sa.Column("dish_id", sa.Uuid(), nullable=False),
        sa.Column("allergen_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["allergen_id"], ["allergens.id"], name=op.f("fk_dish_allergens_allergen_id")
        ),
        sa.ForeignKeyConstraint(
            ["dish_id"], ["dishes.id"], name=op.f("fk_dish_allergens_dish_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("dish_id", "allergen_id", name=op.f("pk_dish_allergens")),
    )
    op.create_index(
        op.f("ix_dish_allergens_allergen_id"), "dish_allergens", ["allergen_id"], unique=False
    )
    op.create_table(
        "orders",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("confirmation_id", sa.Uuid(), nullable=False),
        sa.Column("delivery_address_snapshot", sa.String(), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="placed", nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('placed','preparing','out_for_delivery','delivered','cancelled')",
            name=op.f("ck_orders_status"),
        ),
        sa.CheckConstraint("total_paise > 0", name=op.f("ck_orders_total")),
        sa.ForeignKeyConstraint(
            ["confirmation_id", "user_id", "restaurant_id", "total_paise"],
            [
                "checkout_confirmations.id",
                "checkout_confirmations.user_id",
                "checkout_confirmations.restaurant_id",
                "checkout_confirmations.total_paise",
            ],
            name="fk_orders_confirmation_terms",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"], ["restaurants.id"], name=op.f("fk_orders_restaurant_id")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_orders_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint("confirmation_id", name=op.f("uq_orders_confirmation_id")),
        sa.UniqueConstraint("id", "restaurant_id", name=op.f("uq_orders_id_restaurant_id")),
    )
    op.create_index(op.f("ix_orders_restaurant_id"), "orders", ["restaurant_id"], unique=False)
    op.create_index("ix_orders_user_time", "orders", ["user_id", "created_at"], unique=False)
    op.create_table(
        "order_items",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Uuid(), nullable=False),
        sa.Column("dish_name", sa.String(length=160), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_paise", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_order_items_quantity")),
        sa.CheckConstraint("unit_price_paise > 0", name=op.f("ck_order_items_unit_price")),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            name=op.f("fk_order_items_dish_id_restaurant_id"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "restaurant_id"],
            ["orders.id", "orders.restaurant_id"],
            name=op.f("fk_order_items_order_id_restaurant_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_items")),
        sa.UniqueConstraint("order_id", "dish_id", name=op.f("uq_order_items_order_id_dish_id")),
    )
    op.create_index(op.f("ix_order_items_dish_id"), "order_items", ["dish_id"], unique=False)
    op.create_table(
        "order_status_history",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('placed','preparing','out_for_delivery','delivered','cancelled')",
            name=op.f("ck_order_status_history_status"),
        ),
        sa.CheckConstraint("sequence > 0", name=op.f("ck_order_status_history_sequence")),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name=op.f("fk_order_status_history_order_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_status_history")),
        sa.UniqueConstraint(
            "order_id", "sequence", name=op.f("uq_order_status_history_order_id_sequence")
        ),
    )

    op.execute("""
        CREATE FUNCTION reject_order_item_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'order item snapshots are immutable' USING ERRCODE = '23514';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER order_item_immutable
        BEFORE UPDATE OR DELETE ON order_items
        FOR EACH ROW EXECUTE FUNCTION reject_order_item_mutation()
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("order_status_history")
    op.drop_index(op.f("ix_order_items_dish_id"), table_name="order_items")
    op.drop_table("order_items")
    op.execute("DROP FUNCTION reject_order_item_mutation()")
    op.drop_index("ix_orders_user_time", table_name="orders")
    op.drop_index(op.f("ix_orders_restaurant_id"), table_name="orders")
    op.drop_table("orders")
    op.drop_index(op.f("ix_dish_allergens_allergen_id"), table_name="dish_allergens")
    op.drop_table("dish_allergens")
    op.drop_index("ix_confirmations_cart_version", table_name="checkout_confirmations")
    op.drop_index(op.f("ix_checkout_confirmations_expires_at"), table_name="checkout_confirmations")
    op.drop_table("checkout_confirmations")
    op.drop_index(op.f("ix_cart_items_dish_id"), table_name="cart_items")
    op.drop_table("cart_items")
    op.drop_index("ix_tool_user_time", table_name="tool_call_logs")
    op.drop_index(op.f("ix_tool_call_logs_request_id"), table_name="tool_call_logs")
    op.drop_table("tool_call_logs")
    op.drop_table("messages")
    op.drop_index("ix_dishes_menu", table_name="dishes")
    op.drop_index("ix_dishes_lower_name", table_name="dishes")
    op.drop_table("dishes")
    op.drop_index(
        "uq_active_cart_per_user", table_name="carts", postgresql_where=sa.text("status = 'active'")
    )
    op.drop_table("carts")
    op.drop_index(op.f("ix_user_profiles_city_id"), table_name="user_profiles")
    op.drop_table("user_profiles")
    op.drop_index(op.f("ix_user_allergens_allergen_id"), table_name="user_allergens")
    op.drop_table("user_allergens")
    op.drop_index("ix_restaurants_lower_name", table_name="restaurants")
    op.drop_index("ix_restaurants_discovery", table_name="restaurants")
    op.drop_index(op.f("ix_restaurants_cuisine_id"), table_name="restaurants")
    op.drop_table("restaurants")
    op.drop_index("ix_conversations_user_time", table_name="conversations")
    op.drop_table("conversations")
    op.drop_table("addresses")
    op.drop_table("users")
    op.drop_table("source_files")
    op.drop_table("diets")
    op.drop_table("cuisines")
    op.drop_table("cities")
    op.drop_table("allergens")
