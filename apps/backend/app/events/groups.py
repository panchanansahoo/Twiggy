"""Live SSE synchronization for collaborative group orders."""

import asyncio
from collections.abc import AsyncIterator
from time import monotonic
from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.guardrails.errors import Denied
from app.schemas.groups import GroupView
from app.services.auth import Principal, authenticate
from app.services.groups import get_group

TERMINAL = frozenset({"ordered", "closed"})


def _frame(view: GroupView) -> str:
    return f"id: {view.version}\nevent: snapshot\ndata: {view.model_dump_json()}\n\n"


async def stream(
    request: Request, principal: Principal, group_id: UUID, initial: GroupView
) -> AsyncIterator[str]:
    """Never hold a database connection while sleeping or waiting on a slow client."""
    settings: Settings = request.app.state.settings
    sessions: async_sessionmaker[AsyncSession] = request.app.state.database.autocommit_sessions
    heartbeat = settings.order_heartbeat_seconds
    poll = settings.order_event_poll_seconds
    last_version = initial.version
    yield "retry: 1500\n\n"
    yield _frame(initial)
    if initial.status in TERMINAL:
        return
    last_send = monotonic()
    while True:
        await asyncio.sleep(min(poll, max(0.0, heartbeat - (monotonic() - last_send))))
        if await request.is_disconnected():
            return
        try:
            async with sessions() as db:
                # Recheck validity, revocation, and active group membership every poll.
                if await authenticate(request, db) != principal:
                    return
                current = await get_group(db, settings, principal, group_id)
        except (HTTPException, Denied):
            return
        if current.version != last_version:
            last_version = current.version
            yield _frame(current)
            last_send = monotonic()
            if current.status in TERMINAL:
                return
        elif monotonic() - last_send >= heartbeat:
            yield "event: heartbeat\ndata: {}\n\n"
            last_send = monotonic()
