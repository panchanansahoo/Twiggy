"""Transactional review, explicit decisions, and atomic synthetic order placement."""

import hmac
from datetime import timedelta
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.security import digest
from app.guardrails.errors import Code, Denied
from app.models.commerce import Cart, CheckoutConfirmation, Order, OrderItem
from app.models.identity import User
from app.repositories.cart import Basket
from app.schemas.orders import (
    Challenge,
    Declined,
    Placement,
    PlaceResult,
    Preview,
    PreviewRequest,
    Receipt,
    Terms,
)
from app.services.cart import CartService
from app.services.cart_quote import Quote
from app.services.checkout import consume, require_current, verify_binding
from app.services.checkout_requests import Ticket
from app.services.order_terms import preview_response, review_terms


async def _locked(ticket: Ticket, token: str) -> CheckoutConfirmation:
    service = ticket.service
    stmt = select(CheckoutConfirmation).where(
        CheckoutConfirmation.user_id == service.owner.user_id,
        CheckoutConfirmation.token_digest == digest(token),
    )
    row = await service.db.scalar(stmt.with_for_update().execution_options(populate_existing=True))
    if row is None or row.snapshot is None:
        raise Denied(Code.INVALID_CONFIRMATION)
    return row


async def preview_order(service: CartService, data: PreviewRequest, key: str | None) -> Preview:
    ticket = await Ticket.acquire(service, key, data)
    token = ticket.issue("preview")
    if ticket.previous:
        previous = await _locked(ticket, token)
        require_current(previous, service.clock())
        await _validate(service, previous)
        require_current(previous, service.clock())
        return preview_response(previous, token)
    basket, result = await service.preview(data.expected_version)
    terms = await review_terms(service, basket, result)
    now = service.clock()
    row = CheckoutConfirmation(
        id=uuid4(),
        created_at=now,
        user_id=service.owner.user_id,
        cart_id=basket.cart.id,
        cart_version=basket.cart.version,
        restaurant_id=result.restaurant_id,
        address_id=basket.address_id,
        total_paise=terms.total_paise,
        terms_digest=result.terms_digest,
        snapshot=terms.model_dump(mode="json"),
        token_digest=digest(token),
        expires_at=now + timedelta(seconds=service.config.confirmation_ttl_seconds),
    )
    service.db.add(row)
    await service.db.flush()
    ticket.remember("preview", row.id)
    result_preview = preview_response(row, token)
    await service.db.commit()
    return result_preview


def _challenge(
    row: CheckoutConfirmation, token: str, *, requires_password_step_up: bool = False
) -> Challenge:
    if (
        not row.challenge_expires_at
        or not row.challenge_digest
        or not hmac.compare_digest(row.challenge_digest, digest(token))
    ):
        raise Denied(Code.INVALID_CHALLENGE)
    return Challenge(
        challenge_id=token,
        expires_at=row.challenge_expires_at,
        total_paise=row.total_paise,
        requires_password_step_up=requires_password_step_up,
    )


def _receipt(order: Order, terms: Terms) -> Receipt:
    return Receipt(
        order_id=order.id,
        placed_at=order.created_at,
        total=terms.total,
        total_paise=order.total_paise,
        estimated_delivery_time=order.created_at + timedelta(minutes=terms.eta_minutes),
    )


async def _retry(ticket: Ticket, row: CheckoutConfirmation) -> PlaceResult:
    previous = ticket.previous
    if previous is None or row.id != previous.confirmation_id:
        raise Denied(Code.IDEMPOTENCY_CONFLICT)
    if previous.outcome == "placed":
        order = (
            await ticket.service.db.scalars(
                select(Order).where(
                    Order.user_id == ticket.service.owner.user_id, Order.confirmation_id == row.id
                )
            )
        ).one()
        return _receipt(order, Terms.model_validate(row.snapshot))
    if previous.outcome == "declined":
        return Declined()
    require_current(row, ticket.service.clock())
    await _validate(ticket.service, row)
    require_current(row, ticket.service.clock())
    return _challenge(
        row,
        ticket.issue("challenge"),
        requires_password_step_up=(
            ticket.service.config.high_value_password_step_up
            and not ticket.service.owner.is_evaluation
        ),
    )


async def _validate(service: CartService, row: CheckoutConfirmation) -> tuple[Basket, Quote, Terms]:
    try:
        basket, result = await service.preview(row.cart_version)
        verify_binding(row, basket, result)
        terms = await review_terms(service, basket, result)
        if terms.model_dump(mode="json") != row.snapshot:
            raise Denied(Code.CONFIRMATION_STALE)
        return basket, result, terms
    except Denied:
        # Eligibility drift permanently cancels this review even if later reversed.
        # This is a terminal rejection before any placement writes have begun.
        row.invalidated_at = service.clock()
        await service.db.commit()
        raise


async def _place(
    ticket: Ticket, row: CheckoutConfirmation, basket: Basket, result: Quote, terms: Terms
) -> Receipt:
    service = ticket.service
    db = service.db
    now = service.clock()
    consume(row, basket, result, now)
    await db.flush()
    order = Order(
        id=uuid4(),
        user_id=row.user_id,
        restaurant_id=row.restaurant_id,
        confirmation_id=row.id,
        total_paise=row.total_paise,
        created_at=now,
        status="placed",
        status_changed_at=now,
        next_transition_at=now + timedelta(seconds=service.config.order_placed_seconds),
        delivery_address_snapshot=terms.delivery_address.model_dump_json(),
    )
    db.add(order)
    await db.flush()
    for item in terms.items:
        db.add(
            OrderItem(
                order_id=order.id,
                restaurant_id=row.restaurant_id,
                dish_id=basket.rows[item.id].dish_id,
                dish_name=item.name,
                quantity=item.quantity,
                unit_price_paise=item.unit_price_paise,
            )
        )
    # The database appends the initial event and every later transition atomically.
    await db.flush()
    # Retain the ordered cart. New edits start in an empty cart with a later
    # version, so stale edit requests cannot match a reset version counter.
    basket.cart.status = "ordered"
    await db.flush()
    db.add(Cart(user_id=row.user_id, version=basket.cart.version + 1, status="active"))
    ticket.remember("placed", row.id)
    await db.flush()
    return _receipt(order, terms)


async def _decide(
    service: CartService,
    data: Placement,
    key: str | None,
    *,
    current_password: SecretStr | None = None,
) -> PlaceResult:
    ticket = await Ticket.acquire(service, key, data)
    row = await _locked(ticket, data.confirmation_id.get_secret_value())
    if ticket.previous:
        return await _retry(ticket, row)
    require_current(row, service.clock())
    if data.action == "decline":
        row.invalidated_at = service.clock()
        ticket.remember("declined", row.id)
        return Declined()

    basket, result, terms = await _validate(service, row)
    now = service.clock()
    require_current(row, now)
    if row.confirmed_at is None:
        if data.challenge_id is not None:
            raise Denied(Code.INVALID_CHALLENGE)
        row.confirmed_at = now
        if terms.requires_additional_confirmation:
            token = ticket.issue("challenge")
            row.challenge_digest = digest(token)
            row.challenge_expires_at = min(
                row.expires_at, now + timedelta(seconds=service.config.challenge_ttl_seconds)
            )
            ticket.remember("challenge", row.id)
            return _challenge(
                row,
                token,
                requires_password_step_up=(
                    service.config.high_value_password_step_up and not service.owner.is_evaluation
                ),
            )
    else:
        if not terms.requires_additional_confirmation or not data.challenge_id:
            raise Denied(Code.ADDITIONAL_APPROVAL_REQUIRED)
        _challenge(row, data.challenge_id.get_secret_value())
        if data.approved_total_paise != terms.total_paise or now <= row.confirmed_at:
            raise Denied(Code.INVALID_CHALLENGE)
        if (
            service.config.high_value_password_step_up
            and not service.owner.is_evaluation
            and terms.requires_additional_confirmation
        ):
            if service.passwords is None or current_password is None:
                raise Denied(Code.INVALID_APPROVAL)
            encoded = await service.db.scalar(
                select(User.password_hash).where(User.id == service.owner.user_id)
            )
            if not await service.passwords.matches(current_password, encoded):
                raise Denied(Code.INVALID_APPROVAL)
        row.additional_confirmed_at = now
    return await _place(ticket, row, basket, result, terms)


async def place_order(
    service: CartService,
    data: Placement,
    key: str | None,
    *,
    current_password: SecretStr | None = None,
) -> PlaceResult:
    """Both REST and MCP commit the same placement transaction and handle closure races."""
    try:
        result = await _decide(service, data, key, current_password=current_password)
        await service.db.commit()
        return result
    except IntegrityError as exc:
        await service.db.rollback()
        if (
            exc.orig
            and getattr(exc.orig.__cause__, "constraint_name", None)
            == "ck_orders_open_at_placement"
        ):
            raise Denied(Code.RESTAURANT_CLOSED) from exc
        raise
