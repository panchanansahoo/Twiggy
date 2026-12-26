from datetime import time
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Entity


class SourceFile(Entity):
    """Exact catalog bytes for provenance. Never project these into a tool response."""

    __tablename__ = "source_files"
    __table_args__ = (
        UniqueConstraint("filename", "sha256"),
        CheckConstraint("sha256 ~ '^[a-f0-9]{64}$'", name="digest"),
    )
    filename: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(deferred=True)


class City(Entity):
    __tablename__ = "cities"
    name: Mapped[str] = mapped_column(String(80), unique=True)
    timezone: Mapped[str] = mapped_column(String(64), server_default="Asia/Kolkata")


class Cuisine(Entity):
    __tablename__ = "cuisines"
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(80))


class Diet(Entity):
    __tablename__ = "diets"
    code: Mapped[str] = mapped_column(String(64), unique=True)


class Allergen(Entity):
    __tablename__ = "allergens"
    __table_args__ = (CheckConstraint("code ~ '^[a-z][a-z0-9_]*$'", name="canonical_code"),)
    code: Mapped[str] = mapped_column(String(64), unique=True)


class Restaurant(Entity):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("source_id ~ '^R[0-9]{3}$'", name="source_id"),
        CheckConstraint("btrim(name) <> ''", name="name"),
        CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="location"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="rating"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="price_band"),
        CheckConstraint("opens_at <> closes_at", name="hours"),
        Index("ix_restaurants_discovery", "city_id", "is_open", "cuisine_id"),
        Index("ix_restaurants_lower_name", text("lower(name)")),
    )
    source_id: Mapped[str] = mapped_column(String(4), unique=True)
    source_file_id: Mapped[UUID] = mapped_column(ForeignKey("source_files.id"))
    name: Mapped[str] = mapped_column(String(160))
    city_id: Mapped[UUID] = mapped_column(ForeignKey("cities.id"))
    cuisine_id: Mapped[UUID] = mapped_column(ForeignKey("cuisines.id"), index=True)
    description: Mapped[str] = mapped_column(deferred=True, deferred_raiseload=True)
    lat: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    lng: Mapped[Decimal] = mapped_column(Numeric(8, 5))
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))
    opens_at: Mapped[time]
    closes_at: Mapped[time]
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Entity):
    __tablename__ = "dishes"
    __table_args__ = (
        UniqueConstraint("id", "restaurant_id"),
        CheckConstraint("source_id ~ '^D[0-9]{4}$'", name="source_id"),
        CheckConstraint("btrim(name) <> ''", name="name"),
        CheckConstraint("veg_type IN ('veg','egg','nonveg')", name="veg_type"),
        CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="jain"),
        CheckConstraint("declared_allergen_count >= 0", name="allergen_count"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="spice"),
        CheckConstraint("price_paise > 0", name="price"),
        CheckConstraint("prep_minutes > 0", name="prep"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="rating"),
        Index("ix_dishes_menu", "restaurant_id", "veg_type", "price_paise"),
        Index("ix_dishes_lower_name", text("lower(name)")),
    )
    source_id: Mapped[str] = mapped_column(String(5), unique=True)
    source_file_id: Mapped[UUID] = mapped_column(ForeignKey("source_files.id"))
    restaurant_id: Mapped[UUID] = mapped_column(ForeignKey("restaurants.id"))
    name: Mapped[str] = mapped_column(String(160))
    veg_type: Mapped[str] = mapped_column(String(16))
    jain_friendly: Mapped[bool]
    declared_allergen_count: Mapped[int | None]
    is_available: Mapped[bool] = mapped_column(server_default="true")
    spice_level: Mapped[int]
    price_paise: Mapped[int] = mapped_column(BigInteger)
    prep_minutes: Mapped[int]
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))


class DishAllergen(Base):
    __tablename__ = "dish_allergens"
    dish_id: Mapped[UUID] = mapped_column(
        ForeignKey("dishes.id", ondelete="CASCADE"), primary_key=True
    )
    allergen_id: Mapped[UUID] = mapped_column(
        ForeignKey("allergens.id"), primary_key=True, index=True
    )
