"""Read the streamed bytes through a real loopback socket, without buffering the response."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from uuid import UUID

import pytest
from fastapi import FastAPI, Request
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.api import tracking
from app.core.config import Settings
from app.events.orders import stream
from app.schemas.tracking import Event
from app.services.auth import Principal
from app.services.lifecycle import advance_batch
from tests.loopback import running_api
from tests.orders.helpers import place, start

pytestmark = pytest.mark.integration


@pytest.fixture
async def server(api: FastAPI) -> AsyncIterator[str]:
    api.state.settings = api.state.settings.model_copy(
        update={"order_event_poll_seconds": 0.05, "order_heartbeat_seconds": 0.15}
    )
    async with running_api(api, lifespan="off") as url:
        yield url


async def next_frame(lines: AsyncIterator[str], event_type: str) -> dict[str, str]:
    event: dict[str, str] = {}
    async with asyncio.timeout(8):
        async for line in lines:
            if not line:
                if event.get("event") == event_type:
                    return event
                event = {}
            else:
                key, _, value = line.partition(": ")
                event[key] = value
    raise AssertionError("stream ended before the expected event")


async def test_live_sequence_heartbeat_and_resume(
    server: str, client: AsyncClient, seeded_engine: AsyncEngine, settings: Settings
) -> None:
    review = await start(client)
    receipt = (await place(client, review)).json()
    path = "/api/orders/" + receipt["order_id"] + "/events"
    t = datetime.fromisoformat(receipt["placed_at"])
    async with AsyncClient(
        base_url=server, headers={"Authorization": client.headers["Authorization"]}, trust_env=False
    ) as live:
        async with live.stream("GET", path) as response:
            assert (
                response.status_code == 200
                and "text/event-stream" in response.headers["content-type"]
            )
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["x-accel-buffering"] == "no"
            lines = response.aiter_lines()
            first = await next_frame(lines, "status")
            assert first["id"] == "1" and json.loads(first["data"])["status"] == "PLACED"
            assert set(json.loads(first["data"])) == {
                "order_id",
                "sequence",
                "status",
                "created_at",
            }
            assert await next_frame(lines, "heartbeat") == {"event": "heartbeat", "data": "{}"}
            async with async_sessionmaker(seeded_engine).begin() as db:
                await advance_batch(db, settings, now=t + timedelta(seconds=15))
            second = await next_frame(lines, "status")
            assert second["id"] == "2" and json.loads(second["data"])["status"] == "ACCEPTED"
        # Offline while the remaining three transitions commit.
        async with async_sessionmaker(seeded_engine).begin() as db:
            await advance_batch(db, settings, now=t + timedelta(minutes=5))
        async with live.stream("GET", path, headers={"Last-Event-ID": "2"}) as resumed:
            lines = resumed.aiter_lines()
            for i, status in enumerate(("PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"), 3):
                event = await next_frame(lines, "status")
                assert event["id"] == str(i)
                assert json.loads(event["data"])["status"] == status
            assert [line async for line in lines] == []
        assert (await live.get(path, headers={"Last-Event-ID": "5"})).status_code == 204
        for value in ("6", "-1", "bad"):
            assert (await live.get(path, headers={"Last-Event-ID": value})).status_code == 422
        assert (await live.get(path)).text.count("event: status") == 1
        assert (await live.get(path, headers={"Last-Event-ID": "0"})).text.count(
            "event: status"
        ) == 5


@pytest.mark.parametrize("end", ["disconnect", "logout", "cancel"])
async def test_stream_cleanup(
    client: AsyncClient, server: str, monkeypatch: pytest.MonkeyPatch, end: str
) -> None:
    stopped = asyncio.Event()

    async def observe(
        request: Request, principal: Principal, order_id: UUID, initial: list[Event], cursor: int
    ) -> AsyncIterator[str]:
        try:
            async for frame in stream(request, principal, order_id, initial, cursor):
                yield frame
        finally:
            stopped.set()

    monkeypatch.setattr(tracking, "stream", observe)
    review = await start(client)
    receipt = (await place(client, review)).json()
    path = "/api/orders/" + receipt["order_id"]
    async with AsyncClient(
        base_url=server, headers={"Authorization": client.headers["Authorization"]}, trust_env=False
    ) as live:
        async with live.stream("GET", path + "/events") as response:
            lines = response.aiter_lines()
            assert (await next_frame(lines, "status"))["id"] == "1"
            if end == "logout":
                assert (await client.post("/api/auth/logout")).status_code == 204
                assert not any("event: status" in line for line in [s async for s in lines])
            if end == "cancel":
                assert (await client.post(path + "/cancel")).status_code == 200
                cancelled = await next_frame(lines, "status")
                assert json.loads(cancelled["data"])["status"] == "CANCELLED"
                assert [s async for s in lines] == []
    async with asyncio.timeout(5):
        await stopped.wait()
