from datetime import timedelta

import pytest_asyncio
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models.catalog import Restaurant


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
