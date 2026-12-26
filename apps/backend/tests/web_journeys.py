"""Explicit browser suite. Requires the production Next build and installed Playwright."""

import asyncio
import os
import shutil
from datetime import timedelta
from pathlib import Path
from secrets import token_hex
from urllib.parse import urlsplit

import pytest
from pydantic import SecretStr
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.models.catalog import Restaurant
from app.models.conversation import ToolCallLog
from tests.loopback import running_api
from tests.seeded import seeded_engine

__all__ = ["seeded_engine"]
WEB = Path(__file__).resolve().parents[2] / "web"


@pytest.mark.integration
async def test_browser_commerce(settings: Settings, seeded_engine: AsyncEngine) -> None:
    # Only the disposable schema gets these hours. Production clocks and the
    # database opening check run normally, including on midnight-crossing days.
    async with seeded_engine.begin() as connection:
        now = await connection.scalar(text("SELECT clock_timestamp() AT TIME ZONE 'Asia/Kolkata'"))
        assert now is not None
        await connection.execute(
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
                "groq_api_key": SecretStr(""),
                "gemini_api_key": SecretStr(""),
                "log_level": "WARNING",
                "api_limit_per_minute": 2000,
                "mcp_allowed_hosts": ("127.0.0.1:*",),
                "order_worker_enabled": True,
                "order_placed_seconds": 3,
                "order_accepted_seconds": 8,
                "order_preparing_seconds": 2,
                "order_out_for_delivery_seconds": 2,
                "order_worker_poll_seconds": 0.3,
                "order_event_poll_seconds": 0.3,
                "order_heartbeat_seconds": 1.0,
            }
        )
    )
    app.state.database.sessions = async_sessionmaker(seeded_engine, expire_on_commit=False)
    node = shutil.which("node")
    assert node and (WEB / ".next/BUILD_ID").is_file(), "Install Node and build apps/web first"
    async with running_api(app) as url:
        app.state.genie_mcp_port = urlsplit(url).port
        process = await asyncio.create_subprocess_exec(
            node,
            "node_modules/@playwright/test/cli.js",
            "test",
            "--config=playwright.live.config.ts",
            cwd=WEB,
            env={**os.environ, "TWIGGY_INTERNAL_URL": url, "NEXT_TELEMETRY_DISABLED": "1"},
        )
        try:
            async with asyncio.timeout(480):
                assert await process.wait() == 0
        finally:
            if process.returncode is None:
                process.terminate()
                await process.wait()
    async with seeded_engine.connect() as connection:
        attempts = set(
            (
                await connection.execute(
                    select(ToolCallLog.tool_name, ToolCallLog.outcome_code).distinct()
                )
            ).tuples()
        )
        for name in (
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "update_cart_item",
            "replace_cart_item",
            "preview_order",
            "place_order",
            "cancel_order",
            "track_order",
        ):
            assert (name, "OK") in attempts
        for outcome in ("DIET_VIOLATION", "ALLERGEN_CONFLICT", "BUDGET_EXCEEDED"):
            assert ("add_to_cart", outcome) in attempts
