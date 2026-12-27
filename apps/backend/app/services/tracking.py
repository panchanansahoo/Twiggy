"""All customer reads and actions are scoped to the authenticated owner."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.preferences import rupees
from app.guardrails.budget import HIGH_VALUE_PAISE
from app.guardrails.errors import Code, Denied
from app.models.catalog import Dish, Restaurant
from app.models.commerce import CheckoutConfirmation, Order, OrderItem, OrderStatusHistory
from app.schemas.orders import Destination, Venue
from app.schemas.tracking import (
    Details,
    Event,
    OrderPage,
    PurchasedItem,
    SafetyCertificate,
    Status,
    Summary,
    Tracking,
)
from app.services.lifecycle import CANCELLABLE, advance_due, database_time, transition


async def owned(db: AsyncSession, owner: UUID, order_id: UUID, *, writing: bool = False) -> Order:
    order = await db.scalar(
        select(Order)
        .where(Order.user_id == owner, Order.id == order_id)
        .with_for_update(read=not writing)
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise Denied(Code.NOT_FOUND)
    return order


async def history(db: AsyncSession, owner: UUID, order_id: UUID, after: int = 0) -> list[Event]:
    rows = await db.scalars(
        select(OrderStatusHistory)
        .join(Order)
        .where(Order.user_id == owner, Order.id == order_id, OrderStatusHistory.sequence > after)
        .order_by(OrderStatusHistory.sequence)
    )
    return [
        Event(
            order_id=row.order_id,
            sequence=row.sequence,
            status=Status(row.status.upper()),
            created_at=row.created_at,
        )
        for row in rows
    ]


async def summaries(
    db: AsyncSession, owner: UUID, *, order_id: UUID | None = None, offset: int = 0, limit: int = 1
) -> list[Summary]:
    snapshot = CheckoutConfirmation.snapshot
    query = (
        select(
            Order,
            Restaurant.source_id,
            func.coalesce(snapshot["restaurant"]["name"].as_string(), Restaurant.name),
            snapshot["eta_minutes"].as_integer(),
        )
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        .join(CheckoutConfirmation, CheckoutConfirmation.id == Order.confirmation_id)
        .where(Order.user_id == owner)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset(offset)
        .limit(limit)
    )
    if order_id is not None:
        query = query.where(Order.id == order_id)
    rows = await db.execute(query)
    return [
        Summary(
            order_id=order.id,
            restaurant=Venue(id=source_id, name=name),
            status=Status(order.status.upper()),
            can_cancel=order.status in CANCELLABLE,
            placed_at=order.created_at,
            updated_at=order.status_changed_at,
            next_transition_at=order.next_transition_at,
            estimated_delivery_time=order.created_at + timedelta(minutes=minutes)
            if minutes
            else None,
            total=rupees(order.total_paise),
            total_paise=order.total_paise,
        )
        for order, source_id, name, minutes in rows
    ]


async def _summary_and_confirmation(
    db: AsyncSession, owner: UUID, order_id: UUID
) -> tuple[Summary, CheckoutConfirmation]:
    snapshot = CheckoutConfirmation.snapshot
    order, source_id, name, minutes, confirmation = (
        await db.execute(
            select(
                Order,
                Restaurant.source_id,
                func.coalesce(snapshot["restaurant"]["name"].as_string(), Restaurant.name),
                snapshot["eta_minutes"].as_integer(),
                CheckoutConfirmation,
            )
            .join(Restaurant, Restaurant.id == Order.restaurant_id)
            .join(CheckoutConfirmation, CheckoutConfirmation.id == Order.confirmation_id)
            .where(
                Order.user_id == owner,
                Order.id == order_id,
                CheckoutConfirmation.user_id == owner,
            )
            .limit(1)
        )
    ).one()
    summary = Summary(
        order_id=order.id,
        restaurant=Venue(id=source_id, name=name),
        status=Status(order.status.upper()),
        can_cancel=order.status in CANCELLABLE,
        placed_at=order.created_at,
        updated_at=order.status_changed_at,
        next_transition_at=order.next_transition_at,
        estimated_delivery_time=order.created_at + timedelta(minutes=minutes) if minutes else None,
        total=rupees(order.total_paise),
        total_paise=order.total_paise,
    )
    return summary, confirmation


async def list_orders(db: AsyncSession, owner: UUID, page: int, size: int) -> OrderPage:
    offset = (page - 1) * size
    snapshot = CheckoutConfirmation.snapshot
    rows = (
        await db.execute(
            select(
                Order,
                Restaurant.source_id,
                func.coalesce(snapshot["restaurant"]["name"].as_string(), Restaurant.name),
                snapshot["eta_minutes"].as_integer(),
                func.count().over(),
            )
            .join(Restaurant, Restaurant.id == Order.restaurant_id)
            .join(CheckoutConfirmation, CheckoutConfirmation.id == Order.confirmation_id)
            .where(Order.user_id == owner)
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset(offset)
            .limit(size)
        )
    ).all()
    if rows:
        total = int(rows[0][4])
        orders = [
            Summary(
                order_id=order.id,
                restaurant=Venue(id=source_id, name=name),
                status=Status(order.status.upper()),
                can_cancel=order.status in CANCELLABLE,
                placed_at=order.created_at,
                updated_at=order.status_changed_at,
                next_transition_at=order.next_transition_at,
                estimated_delivery_time=order.created_at + timedelta(minutes=minutes)
                if minutes
                else None,
                total=rupees(order.total_paise),
                total_paise=order.total_paise,
            )
            for order, source_id, name, minutes, _ in rows
        ]
        return OrderPage(orders=orders, page=page, page_size=size, total=total)
    total = (
        int(
            await db.scalar(select(func.count()).select_from(Order).where(Order.user_id == owner))
            or 0
        )
        if offset > 0
        else 0
    )
    return OrderPage(orders=[], page=page, page_size=size, total=total)


async def _tracking(db: AsyncSession, order: Order) -> Tracking:
    # The caller holds the order lock so the summary and journal share one revision.
    (summary,) = await summaries(db, order.user_id, order_id=order.id)
    return Tracking(**summary.model_dump(), history=await history(db, order.user_id, order.id))


async def track(db: AsyncSession, owner: UUID, order_id: UUID) -> Tracking:
    return await _tracking(db, await owned(db, owner, order_id))


async def details(db: AsyncSession, owner: UUID, order_id: UUID) -> Details:
    order = await owned(db, owner, order_id)
    summary, confirmation = await _summary_and_confirmation(db, order.user_id, order.id)
    current = Tracking(**summary.model_dump(), history=await history(db, order.user_id, order.id))
    rows = await db.execute(
        select(OrderItem, Dish.source_id)
        .join(Dish, Dish.id == OrderItem.dish_id)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.id)
    )
    items = [
        PurchasedItem(
            dish_id=source_id,
            name=item.dish_name,
            unit_price_paise=item.unit_price_paise,
            quantity=item.quantity,
            line_total_paise=item.quantity * item.unit_price_paise,
        )
        for item, source_id in rows
    ]
    subtotal = sum(item.line_total_paise for item in items)
    fees = order.total_paise - subtotal
    # v0.6.0 stores canonical JSON. Earlier fixtures can have only an unstructured line.
    address = order.delivery_address_snapshot
    destination = Destination.model_validate_json(address) if address.startswith("{") else None
    certificate: SafetyCertificate | None = None
    # A group review stores member-specific checks, not one diner's diet and budget.
    # Do not infer personal guarantees from missing or historical terms.
    if (
        confirmation is not None
        and isinstance(confirmation.snapshot, dict)
        and "group_id" not in confirmation.snapshot
        and isinstance(confirmation.snapshot.get("diet"), str)
        and isinstance(confirmation.snapshot.get("excluded_allergens"), list)
        and "profile_budget_paise" in confirmation.snapshot
        and "order_budget_paise" in confirmation.snapshot
    ):
        snap = confirmation.snapshot or {}
        diet = snap.get("diet")
        excluded = snap.get("excluded_allergens")
        profile_cap = snap.get("profile_budget_paise")
        order_cap = snap.get("order_budget_paise")
        required = 2 if order.total_paise > HIGH_VALUE_PAISE else 1
        completed = (
            2
            if confirmation.additional_confirmed_at is not None
            else (1 if confirmation.confirmed_at is not None else 0)
        )
        effective_cap = (
            order_cap
            if isinstance(order_cap, int)
            else (profile_cap if isinstance(profile_cap, int) else None)
        )
        certificate = SafetyCertificate(
            effective_diet=diet if isinstance(diet, str) else None,
            excluded_allergens=[str(a) for a in excluded] if isinstance(excluded, list) else [],
            profile_budget_paise=profile_cap if isinstance(profile_cap, int) else None,
            order_budget_paise=order_cap if isinstance(order_cap, int) else None,
            total_paise=order.total_paise,
            fees_paise=fees,
            budget_passed=effective_cap is None or order.total_paise <= effective_cap,
            approval_stages_required=required,
            approval_stages_completed=completed,
            confirmed_at=confirmation.confirmed_at,
            second_confirmed_at=confirmation.additional_confirmed_at,
            opening_hours_verified=True,
            description_excluded=True,
            verification_code=confirmation.terms_digest[:12],
        )
    return Details(
        **current.model_dump(),
        items=items,
        delivery_address=destination,
        subtotal_paise=subtotal,
        fees_paise=fees,
        safety_certificate=certificate,
    )


async def cancel(
    db: AsyncSession,
    owner: UUID,
    order_id: UUID,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> Tracking:
    order = await owned(db, owner, order_id, writing=True)
    instant = now or await database_time(db)
    # Lock first, then check the clock. Downtime cannot extend the cancellation window.
    await advance_due(db, order, instant, settings)
    if order.status in CANCELLABLE:
        transition(order, "cancelled", max(instant, order.status_changed_at), settings)
        await db.flush()
    elif order.status != "cancelled":
        # Persist any scheduled transitions that became due before cancellation.
        await db.commit()
        raise Denied(Code.ORDER_NOT_CANCELLABLE)
    result = await _tracking(db, order)
    await db.commit()
    return result
