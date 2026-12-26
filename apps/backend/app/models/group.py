"""Database tables for collaborative group food ordering."""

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

GROUP_STATES = "('open','locked','ordered','closed')"


class GroupOrder(Entity):
    __tablename__ = "group_orders"
    __table_args__ = (
        CheckConstraint(f"status IN {GROUP_STATES}", name="status"),
        CheckConstraint("version > 0", name="version"),
        CheckConstraint("order_budget_paise >= 0", name="budget"),
        CheckConstraint("shared_diet IN ('veg','jain','eggetarian','nonveg')", name="shared_diet"),
        CheckConstraint(
            "(status = 'ordered') = (placed_order_id IS NOT NULL)",
            name="placed_order",
        ),
        CheckConstraint(
            "(challenge_digest IS NULL AND challenge_expires_at IS NULL) OR "
            "(challenge_digest IS NOT NULL AND challenge_expires_at IS NOT NULL "
            "AND confirmed_at IS NOT NULL AND confirmation_expires_at IS NOT NULL "
            "AND challenge_expires_at > confirmed_at "
            "AND challenge_expires_at <= confirmation_expires_at)",
            name="challenge",
        ),
    )
    host_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    city_id: Mapped[UUID] = mapped_column(ForeignKey("cities.id"))
    restaurant_id: Mapped[UUID | None] = mapped_column(ForeignKey("restaurants.id"), index=True)
    title: Mapped[str] = mapped_column(String(120), server_default="Group order")
    status: Mapped[str] = mapped_column(String(16), server_default="open")
    version: Mapped[int] = mapped_column(server_default="1")
    shared_diet: Mapped[str | None] = mapped_column(String(16))
    shared_allergens: Mapped[list[str]] = mapped_column(ARRAY(String(64)), server_default="{}")
    order_budget_paise: Mapped[int | None] = mapped_column(BigInteger)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmation_token_digest: Mapped[str | None] = mapped_column(String(64), unique=True)
    confirmation_terms_digest: Mapped[str | None] = mapped_column(String(64))
    confirmation_snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    confirmation_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmation_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    challenge_digest: Mapped[str | None] = mapped_column(String(64), unique=True)
    challenge_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    additional_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    placed_order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"), unique=True)


class GroupMember(Entity):
    __tablename__ = "group_members"
    __table_args__ = (
        UniqueConstraint("group_id", "user_id"),
        UniqueConstraint("id", "group_id"),
        CheckConstraint("role IN ('host','participant')", name="role"),
        CheckConstraint("status IN ('active','removed')", name="status"),
        Index(
            "uq_group_host_member",
            "group_id",
            unique=True,
            postgresql_where=text("role = 'host'"),
        ),
    )
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("group_orders.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    display_name: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GroupInvite(Entity):
    __tablename__ = "group_invites"
    __table_args__ = (
        CheckConstraint("max_uses IS NULL OR max_uses > 0", name="max_uses"),
        CheckConstraint("use_count >= 0", name="use_count"),
        CheckConstraint("max_uses IS NULL OR use_count <= max_uses", name="within_limit"),
        CheckConstraint("expires_at > created_at", name="expiry"),
    )
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("group_orders.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_uses: Mapped[int | None]
    use_count: Mapped[int] = mapped_column(server_default="0")


class GroupCartItem(Entity):
    __tablename__ = "group_cart_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["member_id", "group_id"],
            ["group_members.id", "group_members.group_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["dish_id", "restaurant_id"], ["dishes.id", "dishes.restaurant_id"]),
        UniqueConstraint("group_id", "member_id", "dish_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("group_orders.id", ondelete="CASCADE"), index=True
    )
    member_id: Mapped[UUID]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    dish_id: Mapped[UUID] = mapped_column(index=True)
    quantity: Mapped[int]


class GroupCheckoutRequest(Entity):
    """Owner-scoped retry ledger for group checkout. No raw keys or secrets stored."""

    __tablename__ = "group_checkout_requests"
    __table_args__ = (
        UniqueConstraint("group_id", "user_id", "key_digest"),
        CheckConstraint("outcome IN ('challenge','placed','declined')", name="outcome"),
        CheckConstraint("(outcome = 'placed') = (order_id IS NOT NULL)", name="order"),
    )
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("group_orders.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    key_digest: Mapped[str] = mapped_column(String(64))
    request_digest: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"))
