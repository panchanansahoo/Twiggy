from collections.abc import AsyncIterator
from secrets import token_hex

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from tests.schedule import open_active_venues
from tests.seeded import seeded_engine

__all__ = ["seeded_engine"]


@pytest.fixture
async def group_api(settings: Settings, seeded_engine: AsyncEngine) -> FastAPI:
    await open_active_venues(seeded_engine)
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
