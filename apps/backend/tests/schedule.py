from datetime import timedelta

import pytest_asyncio
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models.catalog import Restaurant


async def open_active_venues(engine: AsyncEngine) -> None:
    """Keep multi-venue test menus stable in a disposable schema, including overnight."""
    async with engine.begin() as conn:
        now = await conn.scalar(text("SELECT clock_timestamp() AT TIME ZONE 'Asia/Kolkata'"))
        assert now is not None
        await conn.execute(
            update(Restaurant)
            .where(Restaurant.is_open)
            .values(
                opens_at=(now - timedelta(hours=8)).time(),
                closes_at=(now + timedelta(hours=8)).time(),
            )
        )


@pytest_asyncio.fixture(scope="module", loop_scope="module", autouse=True)
async def open_schedule(seeded_engine: AsyncEngine) -> None:
    # Exercise the placement trigger against its real PostgreSQL wall clock.
    async with seeded_engine.begin() as connection:
        local = await connection.scalar(
            text("SELECT clock_timestamp() AT TIME ZONE 'Asia/Kolkata'")
        )
        assert local is not None
        await connection.execute(
            update(Restaurant)
            .where(Restaurant.source_id == "R001")
            .values(
                is_open=True,
                opens_at=(local - timedelta(hours=10)).time(),
                closes_at=(local + timedelta(hours=10)).time(),
            )
        )
