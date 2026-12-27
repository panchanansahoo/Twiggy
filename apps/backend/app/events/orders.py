"""Resumable server-sent events backed by the committed PostgreSQL journal."""

import asyncio
from collections.abc import AsyncIterator
from time import monotonic
from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.schemas.tracking import Event, Status
from app.services.auth import Principal, authenticate
from app.services.tracking import history

TERMINAL = frozenset({Status.CANCELLED, Status.DELIVERED})


def frame(event: Event) -> str:
    return f"id: {event.sequence}\nevent: status\ndata: {event.model_dump_json()}\n\n"


async def stream(
    request: Request, principal: Principal, order_id: UUID, initial: list[Event], cursor: int
) -> AsyncIterator[str]:
    """Never hold a connection while sleeping or while a slow client reads."""
    settings = request.app.state.settings
    sessions: async_sessionmaker[AsyncSession] = request.app.state.database.autocommit_sessions
    heartbeat: float = settings.order_heartbeat_seconds
    poll: float = settings.order_event_poll_seconds
    pending = initial
    yield "retry: 1500\n\n"
    last_send = monotonic()
    while True:
        for event in pending:
            cursor = event.sequence
            yield frame(event)
            if event.status in TERMINAL:
                return
            last_send = monotonic()
        await asyncio.sleep(min(poll, max(0.0, heartbeat - (monotonic() - last_send))))
        if await request.is_disconnected():
            return
        try:
            async with sessions() as db:
                # Recheck validity, rotation, revocation and ownership throughout the stream.
                if await authenticate(request, db) != principal:
                    return
                pending = await history(db, principal.user_id, order_id, after=cursor)
        except HTTPException:
            return
        if not pending and monotonic() - last_send >= heartbeat:
            yield "event: heartbeat\ndata: {}\n\n"
            last_send = monotonic()
