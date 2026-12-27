import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.guardrails.errors import Code, Denied
from app.models.commerce import Order, OrderStatusHistory
from app.services.lifecycle import advance_batch, transition
from app.services.tracking import cancel
from app.workers.orders import scheduler
from tests.orders.helpers import ITEMS, PREVIEW, denial, login, place, start

pytestmark = pytest.mark.integration
ROOT = "/api/orders"
STATES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


async def purchase(client: AsyncClient) -> tuple[str, datetime]:
    p = await start(client)
    receipt = await place(client, p)
    assert receipt.status_code == 200, receipt.text
    return ROOT + "/" + receipt.json()["order_id"], datetime.fromisoformat(
        receipt.json()["placed_at"]
    )


async def tick(engine: AsyncEngine, settings: Settings, at: datetime) -> int:
    async with async_sessionmaker(engine).begin() as db:
        return await advance_batch(db, settings, now=at)


@pytest.fixture(autouse=True)
async def finish_prior_tests(seeded_engine: AsyncEngine, settings: Settings) -> None:
    await tick(seeded_engine, settings, datetime.now(UTC) + timedelta(days=1))


async def test_lifecycle_and_order_list(
    client: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    config = api.state.settings.model_copy(
        update={
            "order_placed_seconds": 2,
            "order_accepted_seconds": 3,
            "order_preparing_seconds": 4,
            "order_out_for_delivery_seconds": 5,
        }
    )
    api.state.settings = config
    path, t = await purchase(client)
    details = (await client.get(path)).json()
    assert details["status"] == "PLACED" and details["total_paise"] == 34300
    assert details["delivery_address"]["city"] == "Bengaluru"
    assert details["items"][0]["dish_id"] == "D0001"
    assert details["items"][0]["line_total_paise"] == details["subtotal_paise"]
    assert details["fees_paise"] == 0 and details["restaurant"]["id"] == "R001"
    assert details["estimated_delivery_time"]
    certificate = details["safety_certificate"]
    assert certificate["effective_diet"] == "veg"
    assert certificate["profile_budget_paise"] == 300000
    assert certificate["approval_stages_completed"] == certificate["approval_stages_required"] == 1
    assert certificate["budget_passed"] and certificate["total_paise"] == details["total_paise"]
    assert "confirmation_id" not in details
    times = [0, 2, 5, 9, 14]
    for i, state in enumerate(STATES):
        at = t + timedelta(seconds=times[i])
        if i:
            assert await tick(seeded_engine, config, at - timedelta(microseconds=1)) == 0
            assert await tick(seeded_engine, config, at) == 1
        track = (await client.get(path + "/track")).json()
        assert track["status"] == state and track["can_cancel"] == (i < 2)
        assert [e["status"] for e in track["history"]] == STATES[: i + 1]
        assert track["history"][-1]["sequence"] == i + 1
        assert datetime.fromisoformat(track["updated_at"]) == at
        assert "delivery_address" not in track
    assert track["next_transition_at"] is None
    denial(await client.post(path + "/cancel"), "ORDER_NOT_CANCELLABLE")
    assert await tick(seeded_engine, config, t + timedelta(days=1)) == 0
    assert (await client.post(ITEMS, json={"dish_id": "D0001"})).status_code == 200
    review = (await client.post(PREVIEW)).json()
    newest = (await place(client, review)).json()["order_id"]
    one = (await client.get(ROOT + "?page_size=1")).json()
    two = (await client.get(ROOT + "?page_size=1&page=2")).json()
    assert one["total"] == two["total"] == 2
    assert one["orders"][0]["order_id"] == newest
    assert two["orders"][0]["status"] == "DELIVERED"
    assert (await client.get(ROOT + "?page=0")).status_code == 422


async def test_owner_isolation(client: AsyncClient) -> None:
    path, _ = await purchase(client)
    owner = client.headers.pop("Authorization")
    urls = [
        ("GET", path),
        ("GET", path + "/track"),
        ("GET", path + "/events"),
        ("POST", path + "/cancel"),
    ]
    for method, url in [*urls, ("GET", ROOT)]:
        assert (await client.request(method, url)).status_code == 401
    await login(client)
    assert (await client.get(ROOT)).json()["orders"] == []
    for method, url in urls:
        result = await client.request(method, url)
        assert result.status_code == 404
        assert result.json()["error"]["code"] == "NOT_FOUND"
    assert (await client.get(ROOT + "/" + str(uuid4()))).status_code == 404
    client.headers["Authorization"] = owner
    assert (await client.get(path + "/track")).json()["status"] == "PLACED"
    assert (await client.get(path + "/events?token=not-accepted")).status_code == 422


@pytest.mark.parametrize("accepted", [False, True])
async def test_cancel_once_and_never_resume(
    client: AsyncClient, settings: Settings, seeded_engine: AsyncEngine, accepted: bool
) -> None:
    path, t = await purchase(client)
    if accepted:
        await tick(seeded_engine, settings, t + timedelta(seconds=15))
    first, second = await asyncio.gather(
        client.post(path + "/cancel"), client.post(path + "/cancel")
    )
    assert first.status_code == second.status_code == 200 and first.json() == second.json()
    assert first.json()["status"] == "CANCELLED" and not first.json()["can_cancel"]
    assert first.json()["next_transition_at"] is None
    assert await tick(seeded_engine, settings, t + timedelta(hours=1)) == 0
    history = (await client.get(path + "/track")).json()["history"]
    assert [e["status"] for e in history] == STATES[: 1 + int(accepted)] + ["CANCELLED"]


@pytest.mark.parametrize("seconds", [45, 90, 120])
async def test_cancel_catches_up_after_outage(
    client: AsyncClient, settings: Settings, seeded_engine: AsyncEngine, seconds: int
) -> None:
    path, t = await purchase(client)
    async with AsyncSession(seeded_engine) as session:
        order_id = UUID(path.split("/")[-1])
        owner = (await session.scalars(select(Order.user_id).where(Order.id == order_id))).one()
        with pytest.raises(Denied) as error:
            await cancel(session, owner, order_id, settings, now=t + timedelta(seconds=seconds))
        assert error.value.code == Code.ORDER_NOT_CANCELLABLE
    assert (await client.get(path + "/track")).json()["status"] == {
        45: "PREPARING",
        90: "OUT_FOR_DELIVERY",
        120: "DELIVERED",
    }[seconds]


async def test_worker_restart_and_contention(
    client: AsyncClient, seeded_engine: AsyncEngine, settings: Settings
) -> None:
    path, t = await purchase(client)
    assert await tick(seeded_engine, settings, t + timedelta(seconds=15)) == 1
    # A new worker skips an uncommitted claim. Rollback restores the original deadline.
    end = t + timedelta(hours=1)
    async with AsyncSession(seeded_engine) as interrupted:
        assert await advance_batch(interrupted, settings, now=end) == 3
        assert await tick(seeded_engine, settings, end) == 0
        await interrupted.rollback()
    assert (await client.get(path + "/track")).json()["status"] == "ACCEPTED"
    counts = await asyncio.gather(*(tick(seeded_engine, settings, end) for _ in range(4)))
    assert sum(counts) == 3
    journal = (await client.get(path + "/track")).json()["history"]
    assert [e["status"] for e in journal] == STATES
    assert [e["sequence"] for e in journal] == [1, 2, 3, 4, 5]
    assert [datetime.fromisoformat(e["created_at"]) - t for e in journal] == [
        timedelta(seconds=s) for s in (0, 15, 45, 90, 120)
    ]


async def test_cancel_racing_worker(
    client: AsyncClient, seeded_engine: AsyncEngine, settings: Settings
) -> None:
    path, t = await purchase(client)
    cancelled, _ = await asyncio.gather(
        client.post(path + "/cancel"), tick(seeded_engine, settings, t + timedelta(seconds=45))
    )
    order = (await client.get(path + "/track")).json()
    if cancelled.status_code == 200:
        assert [e["status"] for e in order["history"]] == ["PLACED", "CANCELLED"]
    else:
        denial(cancelled, "ORDER_NOT_CANCELLABLE")
        assert [e["status"] for e in order["history"]] == STATES[:3]


async def test_invalid_transitions_and_read_only_journal(
    client: AsyncClient, settings: Settings, seeded_engine: AsyncEngine
) -> None:
    path, t = await purchase(client)
    oid = UUID(path.split("/")[-1])
    async with AsyncSession(seeded_engine) as db:
        order = await db.get_one(Order, oid)
        for status in ("placed", "preparing", "out_for_delivery", "delivered", "unknown"):
            with pytest.raises(Denied):
                transition(order, status, t + timedelta(seconds=15), settings)
        for stmt in (
            update(Order)
            .where(Order.id == oid)
            .values(
                status="preparing",
                status_changed_at=t + timedelta(seconds=15),
                next_transition_at=t + timedelta(seconds=60),
            ),
            insert(OrderStatusHistory).values(order_id=oid, status="delivered", sequence=2),
            update(OrderStatusHistory)
            .where(OrderStatusHistory.order_id == oid)
            .values(status="accepted"),
            delete(OrderStatusHistory).where(OrderStatusHistory.order_id == oid),
        ):
            with pytest.raises(IntegrityError):
                async with db.begin_nested():
                    await db.execute(stmt)
    assert len((await client.get(path + "/track")).json()["history"]) == 1


async def test_scheduler_start_stop_and_recovery(
    client: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine, settings: Settings
) -> None:
    # Place in the past within the isolated venue's actual open interval.
    original = datetime.now(UTC) - timedelta(minutes=4)
    api.state.cart_clock = lambda: original
    path, _ = await purchase(client)
    config = settings.model_copy(
        update={"order_worker_enabled": True, "order_worker_poll_seconds": 0.05}
    )
    for _ in range(2):
        async with scheduler(async_sessionmaker(seeded_engine), config):
            async with asyncio.timeout(8):
                for _attempt in range(100):
                    if (await client.get(path + "/track")).json()["status"] == "DELIVERED":
                        break
                    await asyncio.sleep(0.04)
    assert len((await client.get(path + "/track")).json()["history"]) == 5
