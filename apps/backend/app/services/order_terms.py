"""Build an explicit, JSON-safe review from current owner-scoped rows."""

from datetime import timedelta

from sqlalchemy import select

from app.guardrails.errors import Code, Denied
from app.models.catalog import Restaurant
from app.models.commerce import CheckoutConfirmation
from app.models.identity import Address
from app.repositories.cart import Basket
from app.schemas.orders import Destination, Preview, Terms, Venue
from app.services.cart import CartService
from app.services.cart_quote import Quote


async def review_terms(service: CartService, basket: Basket, result: Quote) -> Terms:
    view = result.view
    address = await service.db.scalar(
        select(Address)
        .where(
            Address.id == basket.address_id,
            Address.user_id == service.owner.user_id,
            Address.city_id == basket.user.city.id,
            Address.is_default,
        )
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if (
        address is None
        or address.lat is None
        or address.lng is None
        or not address.address_line.strip()
        or view.eta_minutes is None
        or address.lat != basket.user.lat
        or address.lng != basket.user.lng
    ):
        raise Denied(Code.LOCATION_REQUIRED)
    restaurant = await service.db.scalar(
        select(Restaurant).where(
            Restaurant.id == result.restaurant_id, Restaurant.city_id == address.city_id
        )
    )
    if not restaurant or not view.restaurant_id:
        raise Denied(Code.RESTAURANT_CONFLICT)
    warnings = [
        "Synthetic order. No payment or delivery will take place.",
        "The menu does not certify protection against cross-contact.",
    ]
    if view.required_approvals == 2:
        warnings.append("Orders over ₹2,000 need a second approval.")
    return Terms(
        cart_version=view.version,
        restaurant=Venue(id=view.restaurant_id, name=restaurant.name),
        items=view.items,
        subtotal=view.subtotal,
        fees=view.fees,
        total=view.total,
        subtotal_paise=view.subtotal_paise,
        fees_paise=view.fees_paise,
        total_paise=view.total_paise,
        delivery_address=Destination(
            id=address.id,
            address_line=address.address_line,
            city=basket.user.city.name,
            lat=address.lat,
            lng=address.lng,
        ),
        eta_minutes=view.eta_minutes,
        requires_additional_confirmation=view.required_approvals == 2,
        warnings=warnings,
        diet=view.effective_diet,
        excluded_allergens=view.excluded_allergens,
        profile_budget_paise=view.profile_budget_paise,
        order_budget_paise=view.order_budget_paise,
    )


def preview_response(row: CheckoutConfirmation, token: str) -> Preview:
    terms = Terms.model_validate(row.snapshot)
    return Preview(
        **terms.model_dump(),
        confirmation_id=token,
        expires_at=row.expires_at,
        estimated_delivery_time=row.created_at + timedelta(minutes=terms.eta_minutes),
    )
