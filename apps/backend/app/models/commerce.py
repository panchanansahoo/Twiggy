from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Entity


class Cart(Entity):
    __tablename__ = "carts"
    __table_args__ = (
        UniqueConstraint("id", "restaurant_id"),
        UniqueConstraint("user_id", "id", "restaurant_id"),
        CheckConstraint("status IN ('active','ordered','abandoned')", name="status"),
        CheckConstraint("version > 0", name="version"),
        CheckConstraint("spend_limit_paise >= 0", name="limit"),
        CheckConstraint("extra_diet IN ('veg','jain','eggetarian','nonveg')", name="extra_diet"),
        Index(
            "uq_active_cart_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[UUID | None] = mapped_column(ForeignKey("restaurants.id"))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    version: Mapped[int] = mapped_column(server_default="1")
    spend_limit_paise: Mapped[int | None] = mapped_column(BigInteger)
    extra_diet: Mapped[str | None] = mapped_column(String(16))
    extra_allergens: Mapped[list[str]] = mapped_column(ARRAY(String(64)), server_default="{}")
    default_approval_digest: Mapped[str | None] = mapped_column(String(64))


class CartItem(Entity):
    __tablename__ = "cart_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"], ["carts.id", "carts.restaurant_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["dish_id", "restaurant_id"], ["dishes.id", "dishes.restaurant_id"]),
        UniqueConstraint("cart_id", "dish_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )
    cart_id: Mapped[UUID]
    restaurant_id: Mapped[UUID]
    dish_id: Mapped[UUID] = mapped_column(index=True)
    quantity: Mapped[int]


class CheckoutConfirmation(Entity):
    """A digest of the proposed terms, with separate timestamps for user decisions."""

    __tablename__ = "checkout_confirmations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "cart_id", "restaurant_id"],
            ["carts.user_id", "carts.id", "carts.restaurant_id"],
        ),
        ForeignKeyConstraint(["user_id", "address_id"], ["addresses.user_id", "addresses.id"]),
        UniqueConstraint("id", "user_id", "restaurant_id", "total_paise"),
        UniqueConstraint("id", "user_id"),
        CheckConstraint(
            """(challenge_digest IS NULL AND challenge_expires_at IS NULL) OR
           (challenge_digest IS NOT NULL AND challenge_expires_at IS NOT NULL
             AND total_paise > 200000 AND confirmed_at IS NOT NULL
             AND challenge_expires_at > confirmed_at AND challenge_expires_at <= expires_at
             AND (additional_confirmed_at IS NULL OR
                  additional_confirmed_at < challenge_expires_at))""",
            name="challenge",
        ),
        CheckConstraint("invalidated_at IS NULL OR consumed_at IS NULL", name="terminal"),
        CheckConstraint("cart_version > 0 AND total_paise > 0", name="terms"),
        CheckConstraint("expires_at > created_at", name="expiry"),
        CheckConstraint("confirmed_at >= created_at AND confirmed_at < expires_at", name="first"),
        CheckConstraint(
            """additional_confirmed_at IS NULL OR
           (confirmed_at IS NOT NULL AND additional_confirmed_at > confirmed_at
           AND additional_confirmed_at < expires_at)""",
            name="second",
        ),
        CheckConstraint(
            """consumed_at IS NULL OR
            (confirmed_at IS NOT NULL AND consumed_at >= confirmed_at AND consumed_at < expires_at
            AND (total_paise <= 200000 OR additional_confirmed_at IS NOT NULL)
            AND (additional_confirmed_at IS NULL OR consumed_at >= additional_confirmed_at))""",
            name="consumption",
        ),
        Index("ix_confirmations_cart_version", "cart_id", "cart_version"),
    )
    user_id: Mapped[UUID]
    cart_id: Mapped[UUID]
    restaurant_id: Mapped[UUID]
    address_id: Mapped[UUID]
    cart_version: Mapped[int]
    total_paise: Mapped[int] = mapped_column(BigInteger)
    terms_digest: Mapped[str] = mapped_column(String(64))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    additional_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    challenge_digest: Mapped[str | None] = mapped_column(String(64), unique=True)
    challenge_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB)


class CheckoutRequest(Entity):
    """Successful request outcomes. Never store raw keys or bearer capabilities."""

    __tablename__ = "checkout_requests"
    __table_args__ = (
        UniqueConstraint("user_id", "key_digest"),
        ForeignKeyConstraint(
            ["confirmation_id", "user_id"],
            ["checkout_confirmations.id", "checkout_confirmations.user_id"],
            name="fk_checkout_requests_owner",
        ),
        CheckConstraint("outcome IN ('preview','challenge','placed','declined')", name="outcome"),
    )
    user_id: Mapped[UUID]
    confirmation_id: Mapped[UUID]
    key_digest: Mapped[str] = mapped_column(String(64))
    request_digest: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))


ORDER_STATES = "('placed','accepted','preparing','out_for_delivery','delivered','cancelled')"


class Order(Entity):
    __tablename__ = "orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["confirmation_id", "user_id", "restaurant_id", "total_paise"],
            [
                "checkout_confirmations.id",
                "checkout_confirmations.user_id",
                "checkout_confirmations.restaurant_id",
                "checkout_confirmations.total_paise",
            ],
            name="fk_orders_confirmation_terms",
        ),
        UniqueConstraint("id", "restaurant_id"),
        CheckConstraint(f"status IN {ORDER_STATES}", name="status"),
        CheckConstraint("total_paise > 0", name="total"),
        Index("ix_orders_user_time", "user_id", "created_at"),
        Index(
            "ix_orders_due",
            "next_transition_at",
            "id",
            postgresql_where=text("next_transition_at IS NOT NULL"),
        ),
        CheckConstraint(
            """status_changed_at >= created_at AND (
            (status IN ('cancelled','delivered') AND next_transition_at IS NULL) OR
            (status NOT IN ('cancelled','delivered') AND next_transition_at IS NOT NULL
            AND next_transition_at > status_changed_at))""",
            name="schedule",
        ),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    confirmation_id: Mapped[UUID] = mapped_column(unique=True)
    delivery_address_snapshot: Mapped[str]
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    next_transition_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=text("now() + interval '15 seconds'")
    )
    total_paise: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(24), server_default="placed")


class OrderItem(Entity):
    __tablename__ = "order_items"
    __table_args__ = (
        ForeignKeyConstraint(["order_id", "restaurant_id"], ["orders.id", "orders.restaurant_id"]),
        ForeignKeyConstraint(["dish_id", "restaurant_id"], ["dishes.id", "dishes.restaurant_id"]),
        UniqueConstraint("order_id", "dish_id"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("unit_price_paise > 0", name="unit_price"),
    )
    order_id: Mapped[UUID]
    restaurant_id: Mapped[UUID]
    dish_id: Mapped[UUID] = mapped_column(index=True)
    dish_name: Mapped[str] = mapped_column(String(160))
    quantity: Mapped[int]
    unit_price_paise: Mapped[int] = mapped_column(BigInteger)


class OrderStatusHistory(Entity):
    __tablename__ = "order_status_history"
    __table_args__ = (
        UniqueConstraint("order_id", "sequence"),
        CheckConstraint("sequence > 0", name="sequence"),
        CheckConstraint(f"status IN {ORDER_STATES}", name="status"),
    )
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"))
    sequence: Mapped[int]
    status: Mapped[str] = mapped_column(String(24))
