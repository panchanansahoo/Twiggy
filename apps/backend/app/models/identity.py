from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Entity


class User(Entity):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            """
        (is_evaluation AND email IS NULL AND password_hash IS NULL) OR
        (NOT is_evaluation AND email IS NOT NULL AND password_hash IS NOT NULL
          AND email = lower(email) AND btrim(email) <> '')
        """,
            name="account_credentials",
        ),
    )
    is_evaluation: Mapped[bool] = mapped_column(server_default="true")
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_hash: Mapped[str | None] = mapped_column(deferred=True, deferred_raiseload=True)


class AccountToken(Entity):
    """Single-use hashed token for email verification or password reset."""

    __tablename__ = "account_tokens"
    __table_args__ = (
        CheckConstraint("purpose IN ('verify_email','reset_password')", name="purpose"),
        CheckConstraint("expires_at > created_at", name="expiry"),
        Index("ix_account_tokens_user_purpose", "user_id", "purpose"),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(String(24))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSession(Entity):
    """One login family. Rotation replaces its sole refresh digest under a row lock."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="valid_lifetime"),
        CheckConstraint("generation > 0", name="generation"),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generation: Mapped[int] = mapped_column(server_default="1")
    refresh_digest: Mapped[str | None] = mapped_column(String(64), unique=True)


class RateWindow(Base):
    __tablename__ = "rate_windows"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window: Mapped[int] = mapped_column(BigInteger, index=True)
    hits: Mapped[int]


class UserProfile(Base):
    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint("budget_paise >= 0", name="budget"),
        CheckConstraint("preferred_spice_level BETWEEN 0 AND 5", name="preferred_spice"),
        CheckConstraint("version > 0", name="version"),
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(100), server_default="Twiggy user")
    diet_id: Mapped[UUID] = mapped_column(ForeignKey("diets.id"))
    city_id: Mapped[UUID] = mapped_column(ForeignKey("cities.id"), index=True)
    budget_paise: Mapped[int | None] = mapped_column(BigInteger)
    preferred_spice_level: Mapped[int | None]
    preferred_cuisine: Mapped[str | None] = mapped_column(String(80))
    preferred_restaurant: Mapped[str | None] = mapped_column(String(4))
    inference_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(server_default="1")


class Address(Entity):
    __tablename__ = "addresses"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        Index(
            "uq_default_address_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
        CheckConstraint("(lat IS NULL) = (lng IS NULL)", name="coordinate_pair"),
        CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="location"),
        CheckConstraint("btrim(address_line) <> ''", name="nonempty"),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    city_id: Mapped[UUID] = mapped_column(ForeignKey("cities.id"))
    address_line: Mapped[str] = mapped_column(String(500))
    is_default: Mapped[bool] = mapped_column(server_default="false")
    lat: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))


class UserAllergen(Base):
    __tablename__ = "user_allergens"
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    allergen_id: Mapped[UUID] = mapped_column(
        ForeignKey("allergens.id"), primary_key=True, index=True
    )
