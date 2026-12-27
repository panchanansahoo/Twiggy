"""Serialize each user's active cart and lock canonical data before pricing it."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails.errors import Code, Denied
from app.guardrails.ownership import require_owner
from app.models.catalog import Allergen, City, Diet, Dish, DishAllergen, Restaurant
from app.models.commerce import Cart, CartItem
from app.models.identity import Address, UserAllergen, UserProfile
from app.repositories.discovery import Customer, Item, read_customer


@dataclass(frozen=True)
class Basket:
    cart: Cart
    rows: dict[UUID, CartItem]
    profile: UserProfile
    user: Customer
    address_id: UUID | None


async def load(db: AsyncSession, owner: UUID, expected: int | None) -> Basket:
    # A profile row exists even before the first cart. Every address/profile writer
    # uses the same lock, so simultaneous first additions cannot create two carts.
    profile = await db.scalar(
        select(UserProfile)
        .where(UserProfile.user_id == owner)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if profile is None:
        raise Denied(Code.NOT_FOUND)
    cart = await db.scalar(
        select(Cart)
        .where(Cart.user_id == owner, Cart.status == "active")
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if cart is None:
        cart = Cart(id=uuid4(), user_id=owner, version=0, status="active", extra_allergens=[])
    require_owner(owner, cart, expected)
    rows = await db.scalars(
        select(CartItem)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    user = await read_customer(db, owner)
    return Basket(cart, {line.id: line for line in rows}, profile, user, user.address_id)


@dataclass(frozen=True)
class Catalog:
    dishes: dict[UUID, Item]
    restaurants: dict[UUID, Restaurant]
    candidate: UUID | None


async def catalog(db: AsyncSession, existing: set[UUID], source_id: str | None) -> Catalog:
    if not existing and source_id is None:
        return Catalog({}, {}, None)
    # Coordinate with the publisher's SHARE ROW EXCLUSIVE lock. Concurrent
    # cart readers can share this lock while a new catalog cannot interleave.
    await db.execute(text("LOCK TABLE source_files IN SHARE MODE"))
    criteria: ColumnElement[bool] = Dish.id.in_(existing)
    if source_id:
        criteria = or_(criteria, Dish.source_id == source_id)
    dishes = (
        await db.scalars(
            select(Dish)
            .where(criteria)
            .order_by(Dish.id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    ).all()
    candidate = next((d.id for d in dishes if d.source_id == source_id), None)
    if source_id and candidate is None:
        raise Denied(Code.NOT_FOUND)
    tags: dict[UUID, set[str]] = {d.id: set() for d in dishes}
    for dish_id, tag in await db.execute(
        select(DishAllergen.dish_id, Allergen.code)
        .join(Allergen)
        .where(DishAllergen.dish_id.in_(tags.keys()))
        .with_for_update(read=True)
    ):
        tags[dish_id].add(tag)
    restaurants = await db.scalars(
        select(Restaurant)
        .join(City)
        .where(Restaurant.id.in_({d.restaurant_id for d in dishes}))
        .order_by(Restaurant.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    return Catalog(
        {d.id: Item(d, frozenset(tags[d.id])) for d in dishes},
        {r.id: r for r in restaurants},
        candidate,
    )


async def load_read(
    db: AsyncSession, owner: UUID, instant: datetime
) -> tuple[Basket, Catalog, dict[UUID, bool]]:
    """Lock-free read-only cart snapshot using minimal round-trips."""
    stmt = (
        select(
            UserProfile,
            City,
            Diet.code,
            Address.id,
            Address.lat,
            Address.lng,
            Allergen.code,
            Cart,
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
    profile, city, diet, address_id, lat, lng, _, cart = rows[0]
    tags = frozenset(row[6] for row in rows if row[6])
    user = Customer(city, diet, profile.budget_paise, lat, lng, tags, address_id)
    if cart is None:
        cart = Cart(id=uuid4(), user_id=owner, version=0, status="active", extra_allergens=[])
        return Basket(cart, {}, profile, user, address_id), Catalog({}, {}, None), {}

    opened = func.twiggy_is_open(
        Restaurant.is_open, Restaurant.opens_at, Restaurant.closes_at, City.timezone, instant
    )
    dish_tags = func.array_agg(Allergen.code).filter(Allergen.id.is_not(None))
    item_stmt = (
        select(CartItem, Dish, Restaurant, opened, dish_tags)
        .select_from(CartItem)
        .join(Dish, Dish.id == CartItem.dish_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .join(City, City.id == Restaurant.city_id)
        .outerjoin(DishAllergen, DishAllergen.dish_id == Dish.id)
        .outerjoin(Allergen, Allergen.id == DishAllergen.allergen_id)
        .where(CartItem.cart_id == cart.id)
        .group_by(CartItem.id, Dish.id, Restaurant.id, City.timezone)
        .order_by(CartItem.id)
    )
    line_map: dict[UUID, CartItem] = {}
    dishes: dict[UUID, Item] = {}
    restaurants: dict[UUID, Restaurant] = {}
    venue_open: dict[UUID, bool] = {}
    for line, dish, restaurant, is_active, allergens in await db.execute(item_stmt):
        line_map[line.id] = line
        dishes[dish.id] = Item(dish, frozenset(allergens or ()))
        restaurants[restaurant.id] = restaurant
        venue_open[restaurant.id] = bool(is_active)
    return (
        Basket(cart, line_map, profile, user, address_id),
        Catalog(dishes, restaurants, None),
        venue_open,
    )
