import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models.catalog import Dish, Restaurant
from tests.agent.test_chat import Chat, http, token
from tests.mcp.test_protocol import call, connected
from tests.orders.test_tracking import tick

__all__ = ["http"]
pytestmark = pytest.mark.integration


async def customer(http: AsyncClient) -> Chat:
    result = await http.post(
        "/api/auth/signup",
        json={
            "name": "Test",
            "email": f"{uuid4()}@example.org",
            "password": str(uuid4()),
            "city": "Bengaluru",
            "delivery_address": "Home",
            "lat": 12.97,
            "lng": 77.59,
            "diet": "veg",
        },
    )
    assert result.is_success
    return Chat(http, {"Authorization": "Bearer " + result.json()["access_token"]})


async def purchase(c: Chat, dishes: tuple[str, ...] = ("D0001", "D0010")) -> dict[str, Any]:
    for index, dish in enumerate(dishes):
        r = await c.http.post(
            "/api/cart/items", headers=c.headers, json={"dish_id": dish, "quantity": index + 1}
        )
        assert r.status_code == 200
    p = (await c.http.post("/api/orders/preview", headers=c.headers)).json()
    r = await c.http.post(
        "/api/orders/place", headers=c.headers, json={"confirmation_id": p["confirmation_id"]}
    )
    assert r.status_code == 200 and r.json()["status"] == "placed"
    receipt: dict[str, Any] = r.json()
    return receipt


async def deliver(api: FastAPI, engine: AsyncEngine) -> None:
    await tick(engine, api.state.settings, datetime.now(UTC) + timedelta(days=1))


async def test_read_tools_and_clear(
    http: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    c = await customer(http)
    other = await token(http)
    async with connected(str(http.base_url).rstrip("/"), c.headers["Authorization"]) as (sdk, _):
        assert (await call(sdk, "get_usual_order"))["status"] == "empty"
        receipt = await purchase(c)
        assert (await call(sdk, "get_preferences"))["completed_orders"] == 0
        cancel = await http.post(
            "/api/orders/" + receipt["order_id"] + "/cancel", headers=c.headers
        )
        assert cancel.is_success
        await purchase(c)
        await deliver(api, seeded_engine)
        await purchase(c)
        await deliver(api, seeded_engine)
        assert (await call(sdk, "get_order_history"))["total"] == 3
        p = await call(sdk, "get_preferences")
        assert p["completed_orders"] == 2
        assert p["frequent_dishes"][0]["dish_id"] == "D0010"
        assert p["frequent_dishes"][0]["units"] == 4
        assert p["favorite_restaurants"][0]["restaurant_id"] == "R001"
        assert p["spending_range"] == {"low_paise": 79900, "high_paise": 79900}
        assert p["preferred_cuisine"] and p["preferred_spice_level"] is not None
        meal = p["meals"][0]["meal"]
        offer = await call(sdk, "get_usual_order", meal=meal)
        assert offer["status"] == "ready" and offer["frequency"] == 2
        assert (await call(sdk, "get_usual_order", meal="lunch" if meal != "lunch" else "dinner"))[
            "status"
        ] == "empty"
        async with connected(str(http.base_url).rstrip("/"), other["Authorization"]) as (second, _):
            assert (await call(second, "get_order_history"))["total"] == 0
            assert (await call(second, "get_preferences"))["completed_orders"] == 0
            assert (await call(second, "get_usual_order"))["status"] == "empty"
            await call(
                second,
                "add_usual_to_cart",
                offer_id=offer["offer_id"],
                error="CART_VERSION_CONFLICT",
            )
        explicit = {"preferred_cuisine": "Chinese", "preferred_spice_level": 0}
        patched = await http.patch("/api/preferences", headers=c.headers, json=explicit)
        assert patched.status_code == 200
        saved = await call(sdk, "get_preferences")
        assert all(saved[k] == v for k, v in explicit.items())
        assert (await http.delete("/api/preferences/inferred", headers=c.headers)).is_success
        saved = await call(sdk, "get_preferences")
        assert saved["completed_orders"] == 0 and saved["preferred_spice_level"] == 0
        assert (await call(sdk, "get_usual_order"))["status"] == "empty"
        assert (await call(sdk, "get_order_history"))["total"] == 3
        await purchase(c, ("D0005",))
        await deliver(api, seeded_engine)
        assert (await call(sdk, "get_preferences"))["completed_orders"] == 1


async def test_reorder_dialogue(
    http: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    c = await customer(http)
    assert (await c.ask("Order my usual"))["kind"] == "clarification"
    await purchase(c)
    await deliver(api, seeded_engine)
    offer = await c.ask("Order my usual")
    assert offer["kind"] == "usual" and "2 ×" in offer["message"]
    assert not (await http.get("/api/cart", headers=c.headers)).json()["items"]
    assert (await c.ask("no", offer["message_id"]))["kind"] == "declined"
    offer = await c.ask("Order my usual")
    added = await c.ask("Yes", offer["message_id"])
    assert added["kind"] == "cart"
    assert {i["dish_id"]: i["quantity"] for i in added["data"]["items"]} == {"D0001": 1, "D0010": 2}
    assert (await c.ask("Yes", offer["message_id"]))["kind"] == "clarification"
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 1
    assert (await c.ask("checkout"))["kind"] == "preview"


async def test_changed_profile_blocks_offer(
    http: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    c = await customer(http)
    await purchase(c)
    await deliver(api, seeded_engine)
    offer = await c.ask("Order my usual")
    assert offer["kind"] == "usual"
    assert (
        await http.patch("/api/profile", headers=c.headers, json={"allergens": ["peanuts"]})
    ).is_success
    assert (await c.ask("yes", offer["message_id"]))["kind"] != "cart"
    assert not (await http.get("/api/cart", headers=c.headers)).json()["items"]
    assert (await c.ask("order my usual"))["kind"] == "clarification"


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("is_open", False, "RESTAURANT_CLOSED"),
        ("is_available", False, "DISH_UNAVAILABLE"),
        ("price_paise", 22900, None),
    ],
)
async def test_catalog_drift(
    http: AsyncClient,
    api: FastAPI,
    seeded_engine: AsyncEngine,
    field: str,
    value: int | bool,
    reason: str | None,
) -> None:
    c = await customer(http)
    await purchase(c)
    await deliver(api, seeded_engine)
    async with connected(str(http.base_url).rstrip("/"), c.headers["Authorization"]) as (sdk, _):
        before = await call(sdk, "get_usual_order")
        stmt = (
            update(Restaurant).where(Restaurant.source_id == "R001")
            if field == "is_open"
            else update(Dish).where(Dish.source_id == "D0010")
        )
        async with seeded_engine.begin() as db:
            await db.execute(stmt.values({field: value}))
        try:
            fresh = await call(sdk, "get_usual_order")
            if reason:
                assert (
                    fresh["status"] == "blocked"
                    and fresh["reason"] == reason
                    and not fresh["items"]
                )
            else:
                assert fresh["total_paise"] == 80100
            await call(
                sdk,
                "add_usual_to_cart",
                offer_id=before["offer_id"],
                error=reason or "CART_VERSION_CONFLICT",
            )
            assert not (await call(sdk, "view_cart"))["items"]
        finally:
            async with seeded_engine.begin() as db:
                await db.execute(stmt.values({field: True if reason else 22800}))


async def test_cheaper_personalized_and_history(
    http: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    c = await customer(http)
    await purchase(c)
    await deliver(api, seeded_engine)
    preferences = (await http.get("/api/preferences", headers=c.headers)).json()
    period = preferences["meals"][0]["meal"]
    answer = await c.ask(f"What do I usually order for {period}?")
    assert answer["kind"] == "usual" and period in answer["message"]
    history = await c.ask("Show my order history")
    assert history["kind"] == "history" and "DELIVERED" in history["message"]
    assert (await c.ask("yes", answer["message_id"]))["kind"] == "clarification"
    assert (await c.ask("show my preferences"))["kind"] == "preferences"
    alternatives = await c.ask("Something like last time but cheaper")
    assert alternatives["kind"] == "options"
    assert all(
        d["price_paise"] < 79900 and d["cuisine"] == preferences["preferred_cuisine"]
        for d in alternatives["data"]["dishes"]
    )
    assert (await http.get("/api/cart", headers=c.headers)).json()["items"] == []


async def test_current_limits_and_cart_conflict(
    http: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    c = await customer(http)
    await purchase(c)
    await deliver(api, seeded_engine)
    async with connected(str(http.base_url).rstrip("/"), c.headers["Authorization"]) as (sdk, _):
        cases: list[tuple[dict[str, Any], str]] = [
            ({"additional_allergens": ["peanuts"]}, "ALLERGEN_CONFLICT"),
            ({"additional_diet": "jain"}, "DIET_VIOLATION"),
            ({"order_budget": 700}, "BUDGET_EXCEEDED"),
            ({"max_eta_minutes": 0}, "ETA_EXCEEDED"),
        ]
        for filters, reason in cases:
            offer = await call(sdk, "get_usual_order", **filters)
            assert offer["reason"] == reason and not offer["items"]
        fresh = await call(sdk, "get_usual_order")
        assert fresh["status"] == "ready"
        before = await call(sdk, "add_to_cart", dish_id="D0005", quantity=1)
        await call(
            sdk, "add_usual_to_cart", offer_id=fresh["offer_id"], error="CART_VERSION_CONFLICT"
        )
        assert (await call(sdk, "view_cart")) == before


async def test_clear_invalidates_pending_and_unbound_consent(
    http: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    c = await customer(http)
    await purchase(c)
    await deliver(api, seeded_engine)
    assert (await c.ask("my usual"))["kind"] == "usual"
    assert (await c.ask("yes"))["kind"] == "clarification"
    pending = await c.ask("my usual")
    assert (await http.delete("/api/preferences/inferred", headers=c.headers)).is_success
    assert (await c.ask("Yes", pending["message_id"]))["kind"] != "cart"
    assert not (await http.get("/api/cart", headers=c.headers)).json()["items"]
    assert (await http.get("/api/preferences")).status_code == 401
    assert (
        await http.patch("/api/preferences", headers=c.headers, json={"user_id": str(uuid4())})
    ).status_code == 422


async def test_explicit_spice_ranks_above_inferred(
    http: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    c = await customer(http)
    await purchase(c)
    await deliver(api, seeded_engine)
    current = (await http.get("/api/preferences", headers=c.headers)).json()
    menu = (await http.get("/api/restaurants/R001/menu", headers=c.headers)).json()["dishes"]
    alternative = next(
        d["spice_level"] for d in menu if d["spice_level"] != current["preferred_spice_level"]
    )
    saved = await http.patch(
        "/api/preferences",
        headers=c.headers,
        json={"preferred_spice_level": alternative, "preferred_restaurant": "R001"},
    )
    assert saved.status_code == 200
    reply = await c.ask("Recommend something from R001")
    assert reply["kind"] == "options"
    assert reply["data"]["dishes"][0]["spice_level"] == alternative
    explicit = await c.ask(f"Show menu R001 spice level {current['preferred_spice_level']}")
    assert explicit["kind"] == "options"
    assert all(
        d["spice_level"] == current["preferred_spice_level"] for d in explicit["data"]["dishes"]
    )


async def test_history_frequency_and_latest(
    http: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    c = await customer(http)
    for dish in ("D0001", "D0001", "D0005"):
        await purchase(c, (dish,))
        await deliver(api, seeded_engine)
    async with connected(str(http.base_url).rstrip("/"), c.headers["Authorization"]) as (sdk, _):
        result = await call(sdk, "get_usual_order")
        assert result["frequency"] == 2 and result["items"][0]["dish_id"] == "D0001"
        latest = await call(sdk, "get_usual_order", latest=True)
        assert latest["frequency"] == 1 and latest["items"][0]["dish_id"] == "D0005"
        # Earlier meals match spice 4. They must never be described as the last meal.
        assert (await call(sdk, "get_usual_order", latest=True, spice_level=4))["status"] == "empty"
        old = await call(sdk, "get_order_history", page=2, limit=1)
        assert old["orders"][0]["items"][0]["dish_id"] == "D0001"
        assert "delivery_address" not in old["orders"][0]
        assert (await call(sdk, "get_preferences"))["spending_range"] == {
            "low_paise": 28600,
            "high_paise": 34300,
        }


async def test_concurrent_meal_add_is_atomic(
    http: AsyncClient, api: FastAPI, seeded_engine: AsyncEngine
) -> None:
    c = await customer(http)
    await purchase(c)
    await deliver(api, seeded_engine)
    url = str(http.base_url).rstrip("/")
    bearer = c.headers["Authorization"]
    async with connected(url, bearer) as (one, _), connected(url, bearer) as (two, _):
        quote = await call(one, "get_usual_order")
        results = await asyncio.gather(
            *(
                client.call_tool("add_usual_to_cart", {"offer_id": quote["offer_id"]})
                for client in (one, two)
            )
        )
        assert sum(bool(r.isError) for r in results) == 1
        error = next(r.structuredContent for r in results if r.isError)
        assert error and error["error"]["code"] == "CART_VERSION_CONFLICT"
        cart = await call(one, "view_cart")
        assert {i["dish_id"]: i["quantity"] for i in cart["items"]} == {"D0001": 1, "D0010": 2}
        assert cart["total_paise"] == quote["total_paise"]
        assert (await call(two, "get_order_history"))["total"] == 1
