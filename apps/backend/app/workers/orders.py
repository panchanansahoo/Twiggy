"""Each API process can run a simulator. No per-order tasks or in-memory timers."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import monotonic

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.observability import logger
from app.integrations.vector_store import PineconeStore
from app.services.cleanup import cleanup_expired_state
from app.services.lifecycle import advance_batch


async def simulate(
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings,
    vector_store: PineconeStore | None = None,
) -> None:
    # Delay the first pass past startup so short-lived tests stay quiet, while
    # still running on instances that restart frequently before a full interval.
    next_cleanup = monotonic() + min(60.0, settings.eval_cleanup_interval_seconds)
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
        if settings.eval_cleanup_enabled and monotonic() >= next_cleanup:
            next_cleanup = monotonic() + settings.eval_cleanup_interval_seconds
            try:
                async with sessions.begin() as db:
                    counts = await cleanup_expired_state(db, settings)
                if vector_store is not None and vector_store.enabled and counts.deleted_eval_owners:
                    for owner in counts.deleted_eval_owners:
                        await vector_store.delete_owner(owner)
                if (
                    counts.eval_users
                    or counts.auth_sessions
                    or counts.account_tokens
                    or counts.rate_windows
                ):
                    logger.info(
                        "cleanup.completed",
                        extra={
                            "rate_windows": counts.rate_windows,
                            "auth_sessions": counts.auth_sessions,
                            "account_tokens": counts.account_tokens,
                            "eval_users": counts.eval_users,
                        },
                    )
            except Exception as exc:
                logger.error("cleanup.failed", extra={"error_type": type(exc).__name__})
        await asyncio.sleep(delay)


@asynccontextmanager
async def scheduler(
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings,
    vector_store: PineconeStore | None = None,
) -> AsyncIterator[None]:
    if not settings.order_worker_enabled:
        yield
        return
    async with asyncio.TaskGroup() as tasks:
        task = tasks.create_task(simulate(sessions, settings, vector_store), name="order-simulator")
        try:
            yield
        finally:
            task.cancel()
