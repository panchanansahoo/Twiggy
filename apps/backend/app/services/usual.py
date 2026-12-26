"""Resolve a whole historical meal and price it using the shared locked cart path."""

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import text

from app.guardrails.errors import Code, Denied
from app.guardrails.policies import tighten
from app.repositories.cart import Basket, catalog, load
from app.schemas.preferences import Suggestion, UsualQuery
from app.schemas.tracking import PurchasedItem
from app.services.cart import CartService
from app.services.cart_quote import Line, Quote
from app.services.preferences import USUAL


@dataclass
class Proposed:
    suggestion: Suggestion
    basket: Basket
    lines: dict[UUID, Line]
    quote: Quote


async def propose_usual(service: CartService, query: UsualQuery) -> Proposed | None:
    db = service.db
    owner = service.owner.user_id
    basket = await load(db, owner, query.expected_version)
    if basket.rows:
        raise Denied(Code.CART_VERSION_CONFLICT)
    profile = basket.profile
    spice = query.spice_level if query.spice_level is not None else profile.preferred_spice_level
    row = (
        await db.execute(
            text(USUAL),
            {
                "owner": owner,
                "meal": query.meal,
                "latest": query.latest,
                "favorite": None if query.latest or query.cuisine else profile.preferred_restaurant,
                "spice": spice,
                "cuisine": query.cuisine or profile.preferred_cuisine,
            },
        )
    ).first()
    if row is None:
        return None
    lines = {uuid4(): Line(UUID(dish), qty) for dish, qty in row.bundle.items()}
    records = await catalog(db, {line.dish_id for line in lines.values()}, None)
    if query.max_spice is not None and any(
        item.dish.spice_level > query.max_spice for item in records.dishes.values()
    ):
        raise Denied(Code.DISH_UNAVAILABLE)
    tighten(basket.cart, query.order_budget, query.additional_allergens, query.additional_diet)
    result = await service.price(basket, records, lines, editing=True)
    view = result.view
    if view.violations:
        raise Denied(view.violations[0])
    if not view.restaurant or not basket.address_id or view.eta_minutes is None:
        raise Denied(Code.LOCATION_REQUIRED)
    if query.max_eta_minutes is not None and view.eta_minutes > query.max_eta_minutes:
        raise Denied(Code.ETA_EXCEEDED)
    suggestion = Suggestion(
        status="ready",
        frequency=row.frequency,
        meal=row.meal,
        restaurant_id=view.restaurant.id,
        restaurant=view.restaurant.name,
        cuisine=row.cuisine,
        total_paise=view.total_paise,
        fees_paise=view.fees_paise,
        previous_total_paise=row.total_paise,
        eta_minutes=view.eta_minutes,
        items=sorted(
            [PurchasedItem.model_validate(i, from_attributes=True) for i in view.items],
            key=lambda line: line.dish_id,
        ),
    )
    # An optimistic concurrency marker, never checkout authority. Ignore transient line UUIDs.
    snapshot = (
        f"{owner}:{row.id}:{profile.version}:{basket.cart.version}:"
        f"{query.model_dump_json(exclude={'offer_id'})}:{suggestion.model_dump_json()}"
    )
    suggestion.offer_id = sha256(snapshot.encode()).hexdigest()
    return Proposed(suggestion, basket, lines, result)
