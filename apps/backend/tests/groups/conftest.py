from collections.abc import AsyncIterator
from datetime import timedelta
from secrets import token_hex

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.models.catalog import Restaurant
from tests.seeded import seeded_engine

__all__ = ["seeded_engine"]


@pytest.fixture
async def group_api(settings: Settings, seeded_engine: AsyncEngine) -> FastAPI:
    # Open active venues in the disposable test schema around current database clock.
    async with seeded_engine.begin() as conn:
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
    app = create_app(
        settings.model_copy(
            update={
                "jwt_secret": SecretStr(token_hex(32)),
                "order_worker_enabled": False,
                "order_event_poll_seconds": 0.1,
                "order_heartbeat_seconds": 0.5,
                "api_limit_per_minute": 2000,
                "eval_limit_per_minute": 500,
            }
        )
    )
    app.state.database.sessions = async_sessionmaker(seeded_engine, expire_on_commit=False)
    return app


@pytest.fixture
async def client(group_api: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=group_api), base_url="http://127.0.0.1:8000"
    ) as ac:
        yield ac
