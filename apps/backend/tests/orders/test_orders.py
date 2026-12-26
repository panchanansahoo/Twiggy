import asyncio
from datetime import UTC, datetime, timedelta
from io import StringIO
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.security import digest
from app.models.catalog import Dish, Restaurant
from app.models.commerce import (
    CheckoutConfirmation,
    CheckoutRequest,
    Order,
    OrderItem,
    OrderStatusHistory,
)
from tests.orders.helpers import CART, ITEMS, PLACE, PREVIEW, denial, key, login, place, start

pytestmark = pytest.mark.integration


async def assert_persisted(engine: AsyncEngine, p: dict[str, Any], placed: bool) -> None:
    async with AsyncSession(engine) as db:
        row = (
            await db.scalars(
                select(CheckoutConfirmation).where(
                    CheckoutConfirmation.token_digest == digest(p["confirmation_id"])
                )
            )
        ).one()
        assert row.snapshot is not None and row.snapshot["items"] == p["items"]
        assert p["confirmation_id"] not in str(row.snapshot)
        assert (row.consumed_at is not None) == placed
        orders = (await db.scalars(select(Order).where(Order.user_id == row.user_id))).all()
        assert len(orders) == int(placed)
        if placed:
            order = orders[0]
            assert order.total_paise == p["total_paise"]
            assert p["delivery_address"]["address_line"] in order.delivery_address_snapshot
            items = (
                await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id))
            ).all()
            assert (
                sum(i.unit_price_paise * i.quantity for i in items)
                == order.total_paise - p["fees_paise"]
            )
            assert len(items) == len(p["items"])
            event = (
                await db.scalars(
                    select(OrderStatusHistory).where(OrderStatusHistory.order_id == order.id)
                )
            ).one()
            assert (event.sequence, event.status) == (1, "placed")


async def test_normal_order_and_retries(
    client: AsyncClient, seeded_engine: AsyncEngine, log_stream: StringIO
) -> None:
    p = await start(client, request_key="preview-1")
    assert p["currency"] == "INR" and p["restaurant"]["id"] == "R001"
    assert p["items"][0]["quantity"] == 1 and p["subtotal"] == p["total"] == 343
    assert p["fees"] == 0 and not p["requires_additional_confirmation"]
    assert p["warnings"] and p["delivery_address"]["city"] == "Bengaluru"
    assert datetime.fromisoformat(p["estimated_delivery_time"]) > datetime.now(UTC)
    assert (
        await client.post(PREVIEW, json={"expected_version": 1}, headers=key("preview-1"))
    ).json() == p
    denial(await client.post(PREVIEW, headers=key("preview-1")), "IDEMPOTENCY_CONFLICT")
    denial(await place(client, p, "preview-1"), "IDEMPOTENCY_CONFLICT")
    order = await place(client, p, "place-1")
    assert order.status_code == 200, order.text
    assert order.json()["status"] == "placed" and order.json()["total"] == 343
    assert (await place(client, p, "place-1")).json() == order.json()
    denial(await place(client, p), "CONFIRMATION_REUSED")
    denial(await place(client, p, "place-1", action="decline"), "IDEMPOTENCY_CONFLICT")
    assert not (await client.get(CART)).json()["items"]
    assert p["confirmation_id"] not in log_stream.getvalue()
    await assert_persisted(seeded_engine, p, True)


async def test_missing_invalid_owner_expired_and_declined(
    client: AsyncClient, api: FastAPI
) -> None:
    assert (await client.post(PREVIEW)).status_code == 401
    assert (await client.post(PLACE, json={})).status_code == 401
    await login(client)
    denial(await client.post(PREVIEW), "EMPTY_CART")
    p = await start(client)
    owner = client.headers["Authorization"]
    for body in (
        {},
        {"confirmation_id": ""},
        {"confirmation_id": True},
        {"confirmation_id": p["confirmation_id"], "approved": True},
    ):
        denial(await client.post(PLACE, json=body), "VALIDATION_ERROR")
    denial(await client.post(PLACE, json={"confirmation_id": "invented"}), "INVALID_CONFIRMATION")
    await login(client)
    denial(await place(client, p), "INVALID_CONFIRMATION")
    client.headers["Authorization"] = owner
    assert (await place(client, p, "cancel", action="decline")).json() == {"status": "declined"}
    assert (await place(client, p, "cancel", action="decline")).json() == {"status": "declined"}
    denial(await place(client, p), "CONFIRMATION_STALE")
    p2 = (await client.post(PREVIEW)).json()
    assert p2["confirmation_id"] != p["confirmation_id"]
    api.state.cart_clock = lambda: datetime.fromisoformat(p2["expires_at"])
    denial(await place(client, p2), "CONFIRMATION_EXPIRED")
    assert len((await client.get(CART)).json()["items"]) == 1


@pytest.mark.parametrize("total", [199900, 200000, 200001, 200100])
async def test_fee_inclusive_boundary(
    client: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine, total: int, log_stream: StringIO
) -> None:
    api.state.settings = api.state.settings.model_copy(
        update={"delivery_fee_paise": total - 34300 * 5}
    )
    p = await start(client, 5)
    assert p["total_paise"] == total
    assert p["requires_additional_confirmation"] == (total > 200000)
    first = await place(client, p, "stage-one")
    assert first.status_code == 200, first.text
    assert (await place(client, p, "stage-one")).json() == first.json()
    if total <= 200000:
        assert first.json()["status"] == "placed"
    else:
        challenge = first.json()
        assert challenge["status"] == "additional_confirmation_required"
        assert challenge["challenge_id"] != p["confirmation_id"]
        assert datetime.fromisoformat(challenge["expires_at"]) <= datetime.fromisoformat(
            p["expires_at"]
        )
        await assert_persisted(seeded_engine, p, False)
        assert (await client.get(CART)).json()["items"] == p["items"]
        denial(await place(client, p), "ADDITIONAL_APPROVAL_REQUIRED")
        denial(await place(client, p, additional_confirmation=True), "VALIDATION_ERROR")
        approval = {"challenge_id": challenge["challenge_id"], "approved_total_paise": total}
        denial(await place(client, p, "stage-one", **approval), "IDEMPOTENCY_CONFLICT")
        denial(
            await place(client, p, **{**approval, "challenge_id": p["confirmation_id"]}),
            "INVALID_CHALLENGE",
        )
        denial(
            await place(client, p, **{**approval, "approved_total_paise": 200000}),
            "INVALID_CHALLENGE",
        )
        second = await place(client, p, "stage-two", **approval)
        assert second.status_code == 200 and second.json()["status"] == "placed"
        assert (await place(client, p, "stage-two", **approval)).json() == second.json()
        denial(await place(client, p, **approval), "CONFIRMATION_REUSED")
        assert challenge["challenge_id"] not in log_stream.getvalue()
    await assert_persisted(seeded_engine, p, True)


async def test_expired_challenge(
    client: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    p = await start(client, 6)
    challenge = (await place(client, p)).json()
    api.state.cart_clock = lambda: datetime.fromisoformat(challenge["expires_at"])
    denial(
        await place(
            client, p, challenge_id=challenge["challenge_id"], approved_total_paise=p["total_paise"]
        ),
        "CHALLENGE_EXPIRED",
    )
    await assert_persisted(seeded_engine, p, False)


async def test_stale_version(client: AsyncClient, seeded_engine: AsyncEngine) -> None:
    p = await start(client)
    denial(await client.post(PREVIEW, json={"expected_version": 0}), "CART_VERSION_CONFLICT")
    assert (
        await client.patch(ITEMS + "/" + p["items"][0]["id"], json={"quantity": 2})
    ).status_code == 200
    denial(await place(client, p), "CART_VERSION_CONFLICT")
    denial(await place(client, p), "CONFIRMATION_STALE")
    await assert_persisted(seeded_engine, p, False)


@pytest.mark.parametrize("change", ["address", "allergens", "diet", "budget", "location"])
async def test_profile_drift(client: AsyncClient, seeded_engine: AsyncEngine, change: str) -> None:
    account = await client.post(
        "/api/auth/signup",
        json={
            "name": "Buyer",
            "email": str(uuid4()) + "@example.org",
            "password": str(uuid4()),
            "delivery_address": "Door 123",
            "lat": 12,
            "lng": 77,
            "diet": "veg",
            "city": "Bengaluru",
        },
    )
    assert account.status_code in (200, 201)
    client.headers["Authorization"] = "Bearer " + account.json()["access_token"]
    assert (await client.post(ITEMS, json={"dish_id": "D0010", "quantity": 1})).status_code == 200
    p = (await client.post(PREVIEW)).json()
    url = "/api/profile"
    if change == "address":
        url = "/api/addresses/" + p["delivery_address"]["id"]
    edits = {
        "address": ({"address_line": "New address", "lat": 12, "lng": 77}, "INVALID_CONFIRMATION"),
        "allergens": ({"allergens": ["PeaNuts"]}, "ALLERGEN_CONFLICT"),
        "diet": ({"diet": "nonveg"}, "INVALID_CONFIRMATION"),
        "budget": ({"budget": 1}, "DEFAULT_BUDGET_APPROVAL_REQUIRED"),
        "location": ({"lat": None, "lng": None}, "LOCATION_REQUIRED"),
    }
    patch, code = edits[change]
    assert (await client.patch(url, json=patch)).status_code == 200
    denial(await place(client, p), code)
    if change in ("location", "allergens", "budget"):
        denial(await client.post(PREVIEW), code)
    await assert_persisted(seeded_engine, p, False)


@pytest.mark.parametrize(
    ("field", "changed", "original", "code"),
    [
        ("price_paise", 34301, 34300, "INVALID_CONFIRMATION"),
        ("is_available", False, True, "DISH_UNAVAILABLE"),
        ("is_open", False, True, "RESTAURANT_CLOSED"),
    ],
)
async def test_catalog_drift_between_approvals(
    client: AsyncClient,
    seeded_engine: AsyncEngine,
    field: str,
    changed: int | bool,
    original: int | bool,
    code: str,
) -> None:
    p = await start(client, 6)
    challenge = (await place(client, p)).json()
    stmt = (
        update(Restaurant).where(Restaurant.source_id == "R001")
        if field == "is_open"
        else update(Dish).where(Dish.source_id == "D0001")
    )
    async with seeded_engine.begin() as connection:
        await connection.execute(stmt.values({field: changed}))
    try:
        denial(
            await place(
                client,
                p,
                challenge_id=challenge["challenge_id"],
                approved_total_paise=p["total_paise"],
            ),
            code,
        )
        if field != "price_paise":
            denial(await client.post(PREVIEW), code)
    finally:
        async with seeded_engine.begin() as connection:
            await connection.execute(stmt.values({field: original}))
    denial(await place(client, p), "CONFIRMATION_STALE")
    await assert_persisted(seeded_engine, p, False)


@pytest.mark.parametrize("mode", ["retry", "same_confirmation", "other_preview", "second_stage"])
async def test_concurrent_placement(
    client: AsyncClient, seeded_engine: AsyncEngine, mode: str
) -> None:
    p = await start(client, 6 if mode == "second_stage" else 1)
    other = (await client.post(PREVIEW)).json() if mode == "other_preview" else p
    approval: dict[str, Any] = {}
    if mode == "second_stage":
        first = (await place(client, p)).json()
        approval = {"challenge_id": first["challenge_id"], "approved_total_paise": p["total_paise"]}
    a, b = await asyncio.gather(
        place(client, p, "a", **approval),
        place(client, other, "a" if mode == "retry" else "b", **approval),
    )
    if mode == "retry":
        assert a.status_code == b.status_code == 200 and a.json() == b.json()
    else:
        winner, loser = sorted([a, b], key=lambda resp: resp.status_code)
        assert winner.status_code == 200
        denial(loser, "CART_VERSION_CONFLICT" if mode == "other_preview" else "CONFIRMATION_REUSED")
    await assert_persisted(seeded_engine, p if a.status_code == 200 else other, True)


@pytest.mark.parametrize("count", [1, 6])
async def test_late_failure_rolls_back(
    client: AsyncClient, seeded_engine: AsyncEngine, count: int
) -> None:
    p = await start(client, count)
    approval: dict[str, Any] = {}
    if p["requires_additional_confirmation"]:
        challenge = (await place(client, p)).json()
        approval = {
            "challenge_id": challenge["challenge_id"],
            "approved_total_paise": p["total_paise"],
        }
    # Fail when writing the retry record after consuming the credential, inserting
    # all order rows and finalizing the cart. Only affects this disposable schema.
    async with seeded_engine.begin() as connection:
        await connection.execute(
            text(
                "ALTER TABLE checkout_requests ADD CONSTRAINT "
                "test_failure CHECK (outcome <> 'placed') NOT VALID"
            )
        )
    try:
        failed = await place(client, p, "retry-late", **approval)
        assert failed.status_code == 500 and failed.json()["error"]["code"] == "INTERNAL_ERROR"
        assert "test_failure" not in failed.text
    finally:
        async with seeded_engine.begin() as connection:
            await connection.execute(
                text("ALTER TABLE checkout_requests DROP CONSTRAINT test_failure")
            )
    await assert_persisted(seeded_engine, p, False)
    async with AsyncSession(seeded_engine) as db:
        assert (
            await db.scalar(
                select(CheckoutRequest.id)
                .join(CheckoutConfirmation)
                .where(
                    CheckoutConfirmation.token_digest == digest(p["confirmation_id"]),
                    CheckoutRequest.key_digest == digest("retry-late"),
                )
            )
            is None
        )
    cart = (await client.get(CART)).json()
    assert cart["items"] == p["items"] and cart["version"] == p["cart_version"]
    assert (await place(client, p, "retry-late", **approval)).status_code == 200
    await assert_persisted(seeded_engine, p, True)


async def test_distinct_challenges_and_stale_retries(client: AsyncClient) -> None:
    a = await start(client, 6, "first-preview")
    b = (await client.post(PREVIEW)).json()
    first = (await place(client, a, "first-decision")).json()
    second = (await place(client, b)).json()
    assert first["challenge_id"] != second["challenge_id"]
    denial(
        await place(
            client, b, challenge_id=first["challenge_id"], approved_total_paise=b["total_paise"]
        ),
        "INVALID_CHALLENGE",
    )
    assert (await client.delete(CART)).status_code == 200
    denial(await place(client, a, "first-decision"), "CART_VERSION_CONFLICT")
    denial(
        await client.post(PREVIEW, json={"expected_version": 1}, headers=key("first-preview")),
        "CONFIRMATION_STALE",
    )


async def test_bad_headers_and_versions(client: AsyncClient) -> None:
    await login(client)
    for headers in (
        [("Idempotency-Key", "a"), ("Idempotency-Key", "b")],
        [("Idempotency-Key", "bad key")],
        [("Idempotency-Key", "x" * 129)],
    ):
        denial(await client.post(PREVIEW, headers=headers), "VALIDATION_ERROR")
    for body in ({"expected_version": True}, {"user_id": str(uuid4())}, {"total_paise": 1}):
        denial(await client.post(PREVIEW, json=body), "VALIDATION_ERROR")


async def test_multiple_lines_and_receipt_after_expiry(
    client: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    await login(client)
    for dish in ("D0001", "D0010"):
        assert (await client.post(ITEMS, json={"dish_id": dish, "quantity": 2})).status_code == 200
    p = (await client.post(PREVIEW, json={"expected_version": 2})).json()
    assert len(p["items"]) == 2 and p["total_paise"] == 2 * (34300 + 22800)
    placed = await place(client, p, "after-timeout")
    assert placed.status_code == 200
    api.state.cart_clock = lambda: datetime.fromisoformat(p["expires_at"]) + timedelta(days=1)
    assert (await place(client, p, "after-timeout")).json() == placed.json()
    denial(await place(client, p, "fresh-key"), "CONFIRMATION_REUSED")
    await assert_persisted(seeded_engine, p, True)


async def test_changed_fee_crosses_explicit_limit(
    client: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    await login(client)
    response = await client.post(ITEMS, json={"dish_id": "D0001", "order_budget": 343})
    assert response.status_code == 200
    p = (await client.post(PREVIEW)).json()
    api.state.settings = api.state.settings.model_copy(update={"delivery_fee_paise": 1})
    denial(await place(client, p), "BUDGET_EXCEEDED")
    denial(await client.post(PREVIEW), "BUDGET_EXCEEDED")
    await assert_persisted(seeded_engine, p, False)


async def test_short_preview_caps_challenge(client: AsyncClient, api: FastAPI) -> None:
    api.state.settings = api.state.settings.model_copy(update={"confirmation_ttl_seconds": 30})
    p = await start(client, 6)
    challenge = (await place(client, p)).json()
    assert challenge["expires_at"] == p["expires_at"]
    decline = await place(client, p, action="decline")
    assert decline.json() == {"status": "declined"}
    denial(
        await place(
            client, p, challenge_id=challenge["challenge_id"], approved_total_paise=p["total_paise"]
        ),
        "CONFIRMATION_STALE",
    )
