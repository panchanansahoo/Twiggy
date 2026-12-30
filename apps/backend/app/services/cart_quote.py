"""Price and verify a complete proposed cart using locked server records."""

import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.guardrails.allergens import validate_declared_allergens
from app.guardrails.availability import is_open
from app.guardrails.budget import amounts, check_budget
from app.guardrails.diet import strictest
from app.guardrails.errors import Code, Denied
from app.guardrails.policies import food_policy
from app.repositories.cart import Basket, Catalog
from app.schemas.cart import CartRestaurant, CartView, LineView
from app.services.delivery import estimate_travel


@dataclass(frozen=True)
class Line:
    dish_id: UUID
    quantity: int


@dataclass(frozen=True)
class Quote:
    view: CartView
    terms_digest: str
    restaurant_id: UUID | None


async def quote(
    db: AsyncSession,
    config: Settings,
    basket: Basket,
    catalog: Catalog,
    lines: dict[UUID, Line],
    version: int,
    evaluation: bool,
    instant: datetime,
    *,
    venue_open: dict[UUID, bool] | None = None,
) -> Quote:
    cart, user = basket.cart, basket.user
    issues: list[Code] = []
    views: list[LineView] = []
    metadata = []
    venue_id = None
    for line_id, line in sorted(lines.items(), key=lambda pair: str(pair[0])):
        item = catalog.dishes.get(line.dish_id)
        if item is None:
            raise Denied(Code.SAFETY_INFORMATION_MISSING)
        dish = item.dish
        if venue_id is not None and venue_id != dish.restaurant_id:
            raise Denied(Code.RESTAURANT_CONFLICT)
        venue_id = dish.restaurant_id
        problem = food_policy(user, item, cart.extra_diet, cart.extra_allergens)
        if problem:
            issues.append(problem)
        metadata.append((dish.veg_type, dish.jain_friendly, dish.declared_allergen_count))
        canonical_tags = validate_declared_allergens(dish.declared_allergen_count, item.allergens)
        views.append(
            LineView(
                id=line_id,
                dish_id=dish.source_id,
                name=dish.name,
                quantity=line.quantity,
                unit_price_paise=dish.price_paise,
                line_total_paise=dish.price_paise * line.quantity,
                prep_minutes=dish.prep_minutes,
                allergens=sorted(canonical_tags) if canonical_tags is not None else None,
            )
        )

    venue = catalog.restaurants[venue_id] if venue_id else None
    eta = None
    if venue:
        if venue.city_id != user.city.id:
            issues.insert(0, Code.RESTAURANT_CONFLICT)
        elif not (
            venue_open[venue.id]
            if venue_open is not None and venue.id in venue_open
            else await is_open(db, venue, instant)
        ):
            issues.insert(0, Code.RESTAURANT_CLOSED)
        else:
            travel = estimate_travel(
                venue.lat,
                venue.lng,
                user.lat,
                user.lng,
                config.travel_speed_kmh,
                road_factor=config.travel_road_factor,
                buffer_minutes=config.travel_buffer_minutes,
            )
            if travel is not None:
                eta = max(row.prep_minutes for row in views) + travel.minutes

    totals = amounts(((v.unit_price_paise, v.quantity) for v in views), config.delivery_fee_paise)
    view = CartView(
        cart_id=cart.id if version else None,
        restaurant=CartRestaurant(id=venue.source_id, name=venue.name) if venue else None,
        version=version,
        restaurant_id=venue.source_id if venue else None,
        items=views,
        subtotal_paise=totals.subtotal,
        fees_paise=totals.fees,
        total_paise=totals.total,
        profile_budget_paise=user.budget_paise,
        order_budget_paise=cart.spend_limit_paise,
        effective_diet=strictest(user.diet, cart.extra_diet),
        excluded_allergens=sorted(user.allergens.union(cart.extra_allergens)),
        eta_minutes=eta,
        required_approvals=totals.approvals,
        violations=list(dict.fromkeys(issues)),
    )
    terms = [
        str(cart.user_id),
        str(cart.id),
        basket.profile.version,
        str(basket.address_id),
        str(user.lat),
        str(user.lng),
        metadata,
        # Preserve the signed terms of existing carts across additive display fields.
        view.model_dump(mode="json", exclude={"cart_id", "cart_version", "restaurant", "warnings"}),
    ]
    digest = sha256(json.dumps(terms, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    budget_issue = check_budget(
        totals.total,
        user.budget_paise,
        cart.spend_limit_paise,
        evaluation=evaluation,
        approved=cart.default_approval_digest == digest,
    )
    if budget_issue:
        view.violations.append(budget_issue)
    return Quote(view, digest, venue_id)
