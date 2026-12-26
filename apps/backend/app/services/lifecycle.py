"""Order transitions. Callers hold the order's row lock until transaction end."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.guardrails.errors import Code, Denied
from app.models.commerce import Order

NEXT = {
    "placed": "accepted",
    "accepted": "preparing",
    "preparing": "out_for_delivery",
    "out_for_delivery": "delivered",
}
CANCELLABLE = frozenset({"placed", "accepted"})


async def database_time(db: AsyncSession) -> datetime:
    now: datetime = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    return now


def transition(order: Order, target: str, at: datetime, settings: Settings) -> None:
    due = order.next_transition_at
    if due is None or at < order.status_changed_at:
        raise Denied(Code.INVALID_TRANSITION)
    if target == "cancelled":
        if order.status not in CANCELLABLE or at >= due:
            raise Denied(Code.ORDER_NOT_CANCELLABLE)
    elif NEXT.get(order.status) != target or at != due:
        raise Denied(Code.INVALID_TRANSITION)

    durations = {
        "accepted": settings.order_accepted_seconds,
        "preparing": settings.order_preparing_seconds,
        "out_for_delivery": settings.order_out_for_delivery_seconds,
    }
    order.status = target
    order.status_changed_at = at
    order.next_transition_at = (
        at + timedelta(seconds=durations[target]) if target in durations else None
    )


async def advance_due(db: AsyncSession, order: Order, now: datetime, settings: Settings) -> int:
    """Use each original deadline, including when recovering multiple overdue steps."""
    count = 0
    while (due := order.next_transition_at) is not None and due <= now:
        transition(order, NEXT[order.status], due, settings)
        # One UPDATE per step so the database journals every intermediate state.
        await db.flush()
        count += 1
    return count


async def advance_batch(
    db: AsyncSession, settings: Settings, *, now: datetime | None = None, limit: int = 50
) -> int:
    instant = now or await database_time(db)
    due = await db.scalars(
        select(Order)
        .where(Order.next_transition_at <= instant)
        .order_by(Order.next_transition_at, Order.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    count = 0
    for order in due:
        count += await advance_due(db, order, instant, settings)
    return count
