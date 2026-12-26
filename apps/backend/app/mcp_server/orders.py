"""Checkout and lifecycle adapters use the same principals and transactions as REST."""

from typing import Annotated
from uuid import UUID

from pydantic import Field, RootModel

from app.schemas.identity import Input
from app.schemas.orders import Placement, PlaceResult, Preview, PreviewRequest
from app.schemas.tracking import Tracking
from app.services import orders, tracking
from app.services.cart import CartService

RetryKey = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]


class Review(PreviewRequest):
    idempotency_key: RetryKey | None = None


class Decision(Placement):
    idempotency_key: RetryKey | None = None


class Result(RootModel[PlaceResult]):
    """Receipt, second-stage request, or declined decision."""


class OrderId(Input):
    order_id: UUID


async def preview_order(service: CartService, command: Review) -> Preview:
    return await orders.preview_order(service, command, command.idempotency_key)


async def place_order(service: CartService, command: Decision) -> Result:
    return Result(await orders.place_order(service, command, command.idempotency_key))


async def track_order(service: CartService, command: OrderId) -> Tracking:
    return await tracking.track(service.db, service.owner.user_id, command.order_id)


async def cancel_order(service: CartService, command: OrderId) -> Tracking:
    return await tracking.cancel(
        service.db, service.owner.user_id, command.order_id, service.config
    )
