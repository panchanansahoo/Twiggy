"""Lock and validate the server's record. All writes share the caller's transaction."""

import hmac
from datetime import datetime
from uuid import UUID

from sqlalchemy import select

from app.guardrails.errors import Code, Denied
from app.models.commerce import CheckoutConfirmation
from app.repositories.cart import Basket
from app.services.cart import CartService
from app.services.cart_quote import Quote


def require_current(row: CheckoutConfirmation, now: datetime) -> None:
    if row.consumed_at is not None:
        raise Denied(Code.CONFIRMATION_REUSED)
    if row.invalidated_at is not None:
        raise Denied(Code.CONFIRMATION_STALE)
    if now >= row.expires_at:
        raise Denied(Code.CONFIRMATION_EXPIRED)
    if row.challenge_expires_at is not None and now >= row.challenge_expires_at:
        raise Denied(Code.CHALLENGE_EXPIRED)


def verify_binding(row: CheckoutConfirmation, basket: Basket, result: Quote) -> None:
    if (
        row.user_id != basket.cart.user_id
        or row.cart_id != basket.cart.id
        or row.cart_version != basket.cart.version
        or row.address_id != basket.address_id
        or row.restaurant_id != result.restaurant_id
        or row.total_paise != result.view.total_paise
        or not hmac.compare_digest(row.terms_digest, result.terms_digest)
    ):
        raise Denied(Code.INVALID_CONFIRMATION)


def consume(row: CheckoutConfirmation, basket: Basket, result: Quote, now: datetime) -> None:
    verify_binding(row, basket, result)
    require_current(row, now)
    if row.confirmed_at is None or row.confirmed_at > now:
        raise Denied(Code.INVALID_CONFIRMATION)
    if result.view.required_approvals == 2 and (
        row.additional_confirmed_at is None
        or row.additional_confirmed_at <= row.confirmed_at
        or row.additional_confirmed_at > now
    ):
        raise Denied(Code.ADDITIONAL_APPROVAL_REQUIRED)
    row.consumed_at = now


async def authorize_checkout(service: CartService, confirmation_id: UUID) -> Quote:
    """Legacy decisions only. Public snapshot consumption requires the order transaction."""
    basket, result = await service.preview()
    row = await service.db.scalar(
        select(CheckoutConfirmation)
        .where(
            CheckoutConfirmation.id == confirmation_id,
            CheckoutConfirmation.snapshot.is_(None),
            CheckoutConfirmation.user_id == service.owner.user_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None or row.invalidated_at or row.consumed_at or row.expires_at <= service.clock():
        raise Denied(Code.INVALID_CONFIRMATION)
    consume(row, basket, result, service.clock())
    await service.db.flush()
    return result
