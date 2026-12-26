"""Serialize each user's active cart and lock canonical data before pricing it."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails.errors import Code, Denied
from app.guardrails.ownership import require_owner
from app.models.catalog import Allergen, City, Dish, DishAllergen, Restaurant
from app.models.commerce import Cart, CartItem
from app.models.identity import Address, UserProfile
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
    address_id = await db.scalar(
        select(Address.id).where(
            Address.user_id == owner, Address.is_default, Address.city_id == user.city.id
        )
    )
    return Basket(cart, {line.id: line for line in rows}, profile, user, address_id)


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
