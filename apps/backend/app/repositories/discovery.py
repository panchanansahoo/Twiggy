"""Scoped PostgreSQL reads. The v1 city partition contains 20 venues and 500 dishes."""

from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails.diet import strictest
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


async def read_customer(db: AsyncSession, owner: UUID) -> Customer:
    # Read restrictions and the matching default address together, without PII.
    stmt = (
        select(City, Diet.code, UserProfile.budget_paise, Address.lat, Address.lng, Allergen.code)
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
        .where(UserProfile.user_id == owner)
    )
    rows = (await db.execute(stmt)).all()
    city, diet, budget, lat, lng, _ = rows[0]
    return Customer(city, diet, budget, lat, lng, frozenset(row[5] for row in rows if row[5]))


async def search_customer(db: AsyncSession, owner: UUID) -> Customer:
    user = await read_customer(db, owner)
    cart = await db.scalar(select(Cart).where(Cart.user_id == owner, Cart.status == "active"))
    if cart is None:
        return user
    limits = [v for v in (user.budget_paise, cart.spend_limit_paise) if v is not None]
    return replace(
        user,
        diet=strictest(user.diet, cart.extra_diet),
        allergens=user.allergens.union(cart.extra_allergens),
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
) -> list[Venue]:
    # The shared database function also guards order insertion. Group tags before
    # filtering, so excluding a single tag removes the entire dish.
    opened = func.twiggy_is_open(
        Restaurant.is_open, Restaurant.opens_at, Restaurant.closes_at, City.timezone, instant
    )
    tags = func.array_agg(Allergen.code).filter(Allergen.id.is_not(None))
    stmt = (
        select(Restaurant, Cuisine.name, opened, Dish, tags)
        .select_from(Restaurant)
        .join(City)
        .join(Cuisine)
        .outerjoin(Dish, Dish.restaurant_id == Restaurant.id)
        .outerjoin(DishAllergen, DishAllergen.dish_id == Dish.id)
        .outerjoin(Allergen, Allergen.id == DishAllergen.allergen_id)
        .where(Restaurant.city_id == city_id)
        .group_by(Restaurant.id, Cuisine.name, City.timezone, Dish.id)
    )
    if restaurant_id is not None:
        stmt = stmt.where(Restaurant.source_id == restaurant_id)
    if dish_id is not None:
        stmt = stmt.where(Dish.source_id == dish_id)
    venues: dict[UUID, Venue] = {}
    for restaurant, cuisine, active, dish, allergens in await db.execute(stmt):
        if restaurant.id not in venues:
            venues[restaurant.id] = Venue(restaurant, cuisine, active)
        if dish is not None:
            venues[restaurant.id].items.append(Item(dish, frozenset(allergens or ())))
    return list(venues.values())
