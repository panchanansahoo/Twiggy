from collections.abc import AsyncIterator
from io import StringIO

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.core.config import Settings
from app.core.observability import logger
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        order_worker_enabled=False,
        postgres_password=SecretStr("test-only"),
        jwt_secret=SecretStr("test-signing-key-only-for-unit-tests"),
        cors_origins=("http://localhost:3000",),
        readiness_timeout_seconds=0.1,
        log_level="INFO",
    )


@pytest.fixture
def api(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def log_stream(api: FastAPI, monkeypatch: pytest.MonkeyPatch) -> StringIO:
    stream = StringIO()
    monkeypatch.setattr(logger.handlers[0], "stream", stream)
    return stream


@pytest.fixture
async def client(api: FastAPI) -> AsyncIterator[AsyncClient]:
    # The SDK's AnyIO lifespan must start and stop in one task. MCP tests
    # open it in the test body instead of crossing pytest fixture tasks.
    try:
        async with AsyncClient(
            transport=ASGITransport(app=api), base_url="http://127.0.0.1:8000"
        ) as client:
            yield client
    finally:
        await api.state.database.close()
