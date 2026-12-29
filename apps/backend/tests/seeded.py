"""Exercise real commits and row locking in a disposable migrated PostgreSQL schema."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import cache
from secrets import token_hex
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.config import Settings
from app.dataset.store import seed
from app.dataset.validation import Validation, validate
from app.db.session import Database
from app.main import create_app
from tests.migrations import migrate


@cache
def _validated() -> Validation:
    return validate()


@asynccontextmanager
async def isolated_engine() -> AsyncIterator[AsyncEngine]:
    settings = Settings()
    root = Database(settings)
    schema = "test_auth_" + uuid4().hex
    isolated = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"server_settings": {"search_path": schema}},
    )
    try:
        async with root.engine.begin() as connection:
            await connection.execute(CreateSchema(schema))
            await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            assert await connection.scalar(select(func.current_schema())) == schema
            await connection.run_sync(migrate)
        try:
            async with AsyncSession(isolated) as db:
                await seed(db, _validated())
            yield isolated
        finally:
            await isolated.dispose()
            async with root.engine.begin() as connection:
                await connection.execute(DropSchema(schema, cascade=True))
    finally:
        await root.close()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def seeded_engine() -> AsyncIterator[AsyncEngine]:
    async with isolated_engine() as engine:
        yield engine


@pytest.fixture
def api(settings: Settings, seeded_engine: AsyncEngine) -> FastAPI:
    app = create_app(
        settings.model_copy(
            update={
                "jwt_secret": SecretStr(token_hex(32)),
                "auth_limit_per_minute": 200,
                "mcp_allowed_hosts": ("127.0.0.1:*",),
            }
        )
    )
    app.state.database.sessions = async_sessionmaker(seeded_engine, expire_on_commit=False)
    return app
