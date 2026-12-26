"""Each API process can run a simulator. No per-order tasks or in-memory timers."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.observability import logger
from app.services.lifecycle import advance_batch


async def simulate(sessions: async_sessionmaker[AsyncSession], settings: Settings) -> None:
    while True:
        delay = settings.order_worker_poll_seconds
        try:
            async with sessions.begin() as db:
                await advance_batch(db, settings)
        except Exception as exc:
            # Startup can precede migration. A failed batch is entirely rolled
            # back. Retry from persisted deadlines without logging SQL or values.
            logger.error("orders.tick_failed", extra={"error_type": type(exc).__name__})
            delay = max(5.0, delay)
        await asyncio.sleep(delay)


@asynccontextmanager
async def scheduler(
    sessions: async_sessionmaker[AsyncSession], settings: Settings
) -> AsyncIterator[None]:
    if not settings.order_worker_enabled:
        yield
        return
    async with asyncio.TaskGroup() as tasks:
        task = tasks.create_task(simulate(sessions, settings), name="order-simulator")
        try:
            yield
        finally:
            task.cancel()
