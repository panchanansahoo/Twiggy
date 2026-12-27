"""Authenticated order history, live tracking and cancellation."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import StreamingResponse

from app.api.dependencies import (
    Authenticated,
    ReadAuthenticated,
    ReadSession,
    Session,
    protected,
    read_protected,
)
from app.events.orders import TERMINAL, stream
from app.guardrails.errors import Code, Denied
from app.schemas.tracking import Details, OrderPage, Tracking
from app.services import tracking


def validate_query(request: Request) -> None:
    allowed = {"page", "page_size"} if not request.path_params else set()
    if set(request.query_params) - allowed or any(
        len(request.query_params.getlist(k)) > 1 for k in allowed
    ):
        raise Denied(Code.VALIDATION_ERROR)


router = APIRouter(
    prefix="/api/orders", tags=["Orders"], dependencies=[*protected, Depends(validate_query)]
)
read_router = APIRouter(
    prefix="/api/orders", tags=["Orders"], dependencies=[*read_protected, Depends(validate_query)]
)


@read_router.get("")
async def list_orders(
    owner: ReadAuthenticated,
    db: ReadSession,
    page: Annotated[int, Query(ge=1, le=2_147_483_647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OrderPage:
    """Newest first, restricted to the current user's orders."""
    return await tracking.list_orders(db, owner.user_id, page, page_size)


@router.get("/{order_id}")
async def order_details(order_id: UUID, owner: Authenticated, db: Session) -> Details:
    return await tracking.details(db, owner.user_id, order_id)


@router.get("/{order_id}/track")
async def track_order(order_id: UUID, owner: Authenticated, db: Session) -> Tracking:
    return await tracking.track(db, owner.user_id, order_id)


@router.post("/{order_id}/cancel")
async def cancel_order(
    order_id: UUID, owner: Authenticated, db: Session, request: Request
) -> Tracking:
    """Cancel before preparation. A repeated cancellation returns the same final state."""
    return await tracking.cancel(db, owner.user_id, order_id, request.app.state.settings)


@router.get(
    "/{order_id}/events",
    response_class=StreamingResponse,
    responses={
        200: {"content": {"text/event-stream": {}}},
        204: {"description": "Terminal event already seen"},
    },
)
async def order_events(
    order_id: UUID,
    owner: Authenticated,
    db: Session,
    request: Request,
    last_event_id: Annotated[str | None, Header(pattern=r"^[0-9]{1,10}$")] = None,
) -> Response:
    """Latest state on first connection. Last-Event-ID resumes after that sequence."""
    if len(request.headers.getlist("last-event-id")) > 1:
        raise Denied(Code.VALIDATION_ERROR)
    events = await tracking.history(db, owner.user_id, order_id)
    await db.rollback()  # Release the request's authentication/read connection before streaming.
    if not events:
        raise Denied(Code.NOT_FOUND)
    latest = events[-1]
    cursor = int(last_event_id) if last_event_id is not None else latest.sequence - 1
    if cursor > latest.sequence:
        raise Denied(Code.VALIDATION_ERROR)
    if cursor == latest.sequence and latest.status in TERMINAL:
        return Response(status_code=204)
    initial = [event for event in events if event.sequence > cursor]
    return StreamingResponse(
        stream(request, owner, order_id, initial, cursor),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},
    )
