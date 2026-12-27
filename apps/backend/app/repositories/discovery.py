"""Scoped PostgreSQL reads. The v1 city partition contains 20 venues and 500 dishes."""

from dataclasses import dataclass, field, replace
from datetime import datetime, time
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails.diet import strictest
from app.guardrails.errors import Code, Denied
from app.models.catalog import Allergen, City, Cuisine, Diet, Dish, DishAllergen, Restaurant
from app.models.commerce import Cart
from app.models.identity import Address, UserAllergen, UserProfile


@dataclass(frozen=True)
class Customer:
    city: City
    diet: str
    budget_paise: int | None
    lat: Decimal | None
    lng: Decimal | None
    allergens: frozenset[str]
    address_id: UUID | None = None


@dataclass(frozen=True)
class Item:
    dish: Dish
    allergens: frozenset[str]


@dataclass
class Venue:
    restaurant: Restaurant
    cuisine: str
    is_open: bool
    items: list[Item] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class CatalogRestaurant:
    id: UUID
    source_id: str
    name: str
    lat: Decimal
    lng: Decimal
    rating: Decimal
    opens_at: time
    closes_at: time
    is_open: bool
    price_band: int


@dataclass(frozen=True, slots=True)
class CatalogDish:
    source_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    declared_allergen_count: int | None
    is_available: bool
    spice_level: int
    price_paise: int
    prep_minutes: int
    rating: Decimal


@dataclass(frozen=True, slots=True)
class CatalogItem:
    dish: CatalogDish
    allergens: frozenset[str]


@dataclass(slots=True)
class CatalogVenue:
    restaurant: CatalogRestaurant
    cuisine: str
    is_open: bool
    items: list[CatalogItem] = field(default_factory=list)


ItemLike = Item | CatalogItem
VenueLike = Venue | CatalogVenue

_EMPTY_ALLERGENS: frozenset[str] = frozenset()


async def read_customer(db: AsyncSession, owner: UUID) -> Customer:
    return (await read_customers(db, [owner]))[owner]


async def read_customers(db: AsyncSession, owners: list[UUID]) -> dict[UUID, Customer]:
    if not owners:
        return {}
    # Read restrictions and matching default addresses together, without PII.
    stmt = (
        select(
            UserProfile.user_id,
            City,
            Diet.code,
            UserProfile.budget_paise,
            Address.id,
            Address.lat,
            Address.lng,
            Allergen.code,
        )
        .select_from(UserProfile)
        .join(City)
        .join(Diet)
        .outerjoin(
            Address,
            and_(
                Address.user_id == UserProfile.user_id,
                Address.city_id == City.id,
                Address.is_default,
            ),
        )
        .outerjoin(UserAllergen, UserAllergen.user_id == UserProfile.user_id)
        .outerjoin(Allergen, Allergen.id == UserAllergen.allergen_id)
        .where(UserProfile.user_id.in_(owners))
    )
    rows = (await db.execute(stmt)).all()
    grouped: dict[
        UUID, tuple[City, str, int | None, UUID | None, Decimal | None, Decimal | None, set[str]]
    ] = {}
    for uid, city, diet, budget, address_id, lat, lng, allergen in rows:
        entry = grouped.get(uid)
        if entry is None:
            grouped[uid] = (
                city,
                diet,
                budget,
                address_id,
                lat,
                lng,
                {allergen} if allergen else set(),
            )
        elif allergen:
            entry[6].add(allergen)
    return {
        uid: Customer(city, diet, budget, lat, lng, frozenset(tags), address_id)
        for uid, (city, diet, budget, address_id, lat, lng, tags) in grouped.items()
    }


async def search_customer(db: AsyncSession, owner: UUID) -> Customer:
    # Combine profile, default address, allergens, and active cart restrictions into one round-trip.
    stmt = (
        select(
            City,
            Diet.code,
            UserProfile.budget_paise,
            Address.id,
            Address.lat,
            Address.lng,
            Allergen.code,
            Cart.extra_diet,
            Cart.extra_allergens,
            Cart.spend_limit_paise,
        )
        .select_from(UserProfile)
        .join(City)
        .join(Diet)
        .outerjoin(
            Address,
            and_(
                Address.user_id == UserProfile.user_id,
                Address.city_id == City.id,
                Address.is_default,
            ),
        )
        .outerjoin(UserAllergen, UserAllergen.user_id == UserProfile.user_id)
        .outerjoin(Allergen, Allergen.id == UserAllergen.allergen_id)
        .outerjoin(Cart, and_(Cart.user_id == UserProfile.user_id, Cart.status == "active"))
        .where(UserProfile.user_id == owner)
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        raise Denied(Code.NOT_FOUND)
    city, diet, budget, address_id, lat, lng, _, extra_diet, extra_allergens, spend_limit = rows[0]
    tags = frozenset(row[6] for row in rows if row[6])
    user = Customer(city, diet, budget, lat, lng, tags, address_id)
    if extra_diet is None and extra_allergens is None and spend_limit is None:
        return user
    limits = [v for v in (user.budget_paise, spend_limit) if v is not None]
    return replace(
        user,
        diet=strictest(user.diet, extra_diet),
        allergens=user.allergens.union(extra_allergens or ()),
        budget_paise=min(limits, default=None),
    )


async def city_exists(db: AsyncSession, name: str) -> bool:
    return (
        await db.scalar(select(City.id).where(func.lower(City.name) == name.casefold())) is not None
    )


async def read_catalog(
    db: AsyncSession,
    city_id: UUID,
    instant: datetime,
    restaurant_id: str | None = None,
    dish_id: str | None = None,
) -> list[CatalogVenue]:
    # Evaluate twiggy_is_open once per venue inside a materialized CTE and aggregate
    # allergen codes via PK index lookup per dish (avoids full Sort/GroupAggregate).
    opened = func.twiggy_is_open(
        Restaurant.is_open, Restaurant.opens_at, Restaurant.closes_at, City.timezone, instant
    )
    venue_stmt = (
        select(
            Restaurant.id.label("venue_id"),
            Cuisine.name.label("cuisine_name"),
            opened.label("is_active"),
        )
        .select_from(Restaurant)
        .join(City)
        .join(Cuisine)
        .where(Restaurant.city_id == city_id)
    )
    if restaurant_id is not None:
        venue_stmt = venue_stmt.where(Restaurant.source_id == restaurant_id)
    city_venues = venue_stmt.cte("city_venues").prefix_with("MATERIALIZED")
    allergen_subq = func.array(
        select(Allergen.code)
        .select_from(DishAllergen)
        .join(Allergen, Allergen.id == DishAllergen.allergen_id)
        .where(DishAllergen.dish_id == Dish.id)
        .scalar_subquery()
    )
    # Select only projected columns into slotted dataclasses to skip ORM hydration overhead.
    stmt = (
        select(
            city_venues.c.venue_id,
            Restaurant.source_id,
            Restaurant.name,
            Restaurant.lat,
            Restaurant.lng,
            Restaurant.rating,
            Restaurant.opens_at,
            Restaurant.closes_at,
            Restaurant.is_open,
            Restaurant.price_band,
            city_venues.c.cuisine_name,
            city_venues.c.is_active,
            Dish.source_id,
            Dish.name,
            Dish.veg_type,
            Dish.jain_friendly,
            Dish.declared_allergen_count,
            Dish.is_available,
            Dish.spice_level,
            Dish.price_paise,
            Dish.prep_minutes,
            Dish.rating,
            allergen_subq,
        )
        .select_from(city_venues)
        .join(Restaurant, Restaurant.id == city_venues.c.venue_id)
        .outerjoin(Dish, Dish.restaurant_id == city_venues.c.venue_id)
    )
    if dish_id is not None:
        stmt = stmt.where(Dish.source_id == dish_id)
    venues: dict[UUID, CatalogVenue] = {}
    for (
        venue_id,
        r_source_id,
        r_name,
        r_lat,
        r_lng,
        r_rating,
        opens_at,
        closes_at,
        r_is_open,
        price_band,
        cuisine,
        active,
        d_source_id,
        d_name,
        veg_type,
        jain_friendly,
        declared_allergen_count,
        is_available,
        spice_level,
        price_paise,
        prep_minutes,
        d_rating,
        allergens,
    ) in await db.execute(stmt):
        venue = venues.get(venue_id)
        if venue is None:
            venue = CatalogVenue(
                CatalogRestaurant(
                    venue_id,
                    r_source_id,
                    r_name,
                    r_lat,
                    r_lng,
                    r_rating,
                    opens_at,
                    closes_at,
                    r_is_open,
                    price_band,
                ),
                cuisine,
                active,
            )
            venues[venue_id] = venue
        if d_source_id is not None:
            dish = CatalogDish(
                d_source_id,
                d_name,
                veg_type,
                jain_friendly,
                declared_allergen_count,
                is_available,
                spice_level,
                price_paise,
                prep_minutes,
                d_rating,
            )
            venue.items.append(
                CatalogItem(dish, frozenset(allergens) if allergens else _EMPTY_ALLERGENS)
            )
    return list(venues.values())
