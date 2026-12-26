import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.security import decode
from app.guardrails.errors import Denied
from app.models.catalog import Dish, Restaurant
from app.models.commerce import CheckoutConfirmation
from app.services.auth import Principal
from app.services.cart import CartService
from app.services.checkout import authorize_checkout

pytestmark = pytest.mark.integration
CART = "/api/cart"
ITEMS = CART + "/items"
NOW = datetime(2026, 1, 5, 6, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def clock(api: FastAPI) -> None:
    api.state.cart_clock = lambda: NOW


async def login(client: AsyncClient, **profile: object) -> str:
    data = {"diet": "veg", "allergens": [], "city": "Bengaluru", **profile}
    response = await client.post("/api/eval/token", json=data)
    assert response.status_code == 200
    token: str = response.json()["token"]
    client.headers["Authorization"] = "Bearer " + token
    return token


async def add(client: AsyncClient, dish: str = "D0001", **fields: object) -> Response:
    return await client.post(ITEMS, json={"dish_id": dish, **fields})


async def view(client: AsyncClient) -> dict[str, Any]:
    response = await client.get(CART)
    assert response.status_code == 200
    result: dict[str, Any] = response.json()
    return result


def blocked(response: Response, code: str) -> None:
    assert response.status_code in (403, 404, 409, 422), response.text
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


async def test_cart_lifecycle_and_restaurant_conflicts(client: AsyncClient) -> None:
    assert (await client.get(CART)).status_code == 401
    await login(client)
    assert (await view(client))["version"] == 0
    response = await add(client, expected_version=0)
    assert response.status_code == 200, response.text
    first = response.json()
    assert first["version"] == 1 and first["subtotal_paise"] == 34300
    assert first["total_paise"] == 34300 and first["fees_paise"] == 0
    assert first["eta_minutes"] == 37 and first["required_approvals"] == 1
    path = ITEMS + "/" + first["items"][0]["id"]
    assert (await add(client, quantity=2)).json()["items"][0]["quantity"] == 3
    blocked(
        await client.patch(path, json={"quantity": 2, "expected_version": 1}),
        "CART_VERSION_CONFLICT",
    )
    assert (await client.patch(path, json={"quantity": 2})).json()["total_paise"] == 68600
    before = await view(client)
    blocked(await add(client, "D0151"), "RESTAURANT_CONFLICT")
    blocked(await client.patch(path, json={"dish_id": "D0151"}), "RESTAURANT_CONFLICT")
    blocked(await client.patch(path, json={"dish_id": "D0002"}), "DIET_VIOLATION")
    blocked(await add(client, "D9999"), "NOT_FOUND")
    assert await view(client) == before
    replace = await client.patch(path, json={"dish_id": "D0005"})
    assert replace.json()["items"][0]["quantity"] == 2 and replace.json()["total_paise"] == 57200
    assert replace.json()["eta_minutes"] == 57
    second = (await add(client, "D0001")).json()
    assert second["eta_minutes"] == 57 and len(second["items"]) == 2
    assert second["total_paise"] == 91500
    merged = (await client.patch(path, json={"dish_id": "D0001"})).json()
    assert len(merged["items"]) == 1 and merged["items"][0]["quantity"] == 3
    delete_path = ITEMS + "/" + merged["items"][0]["id"]
    blocked(await client.delete(delete_path + "?expected_version=2"), "CART_VERSION_CONFLICT")
    empty = (await client.delete(delete_path)).json()
    assert empty["items"] == [] and empty["restaurant_id"] is None
    assert empty["version"] == 7 and empty["total_paise"] == 0
    assert (await add(client, "D0151")).json()["restaurant_id"] == "R007"
    blocked(await client.delete(CART + "?expected_version=0"), "CART_VERSION_CONFLICT")
    assert (await client.delete(CART + "?expected_version=8")).json()["version"] == 9
    assert (await view(client))["items"] == []


@pytest.mark.parametrize(
    "diet,allowed",
    [
        ("veg", {"D0001", "D0005"}),
        ("jain", {"D0005"}),
        ("eggetarian", {"D0001", "D0005", "D0159"}),
        ("nonveg", {"D0001", "D0005", "D0159", "D0002"}),
    ],
)
async def test_all_classifications(client: AsyncClient, diet: str, allowed: set[str]) -> None:
    await login(client, diet=diet)
    for dish in ("D0001", "D0005", "D0159", "D0002"):
        response = await add(client, dish)
        if dish in allowed:
            assert response.status_code == 200
            assert (await client.delete(CART)).status_code == 200
        else:
            blocked(response, "DIET_VIOLATION")
            assert not (await view(client))["items"]


@pytest.mark.parametrize(
    "dish,tag",
    [
        ("D0003", "  Tree Nuts "),
        ("D0003", "GLUTEN"),
        ("D0010", " PeAnUtS "),
        ("D0159", "eggs"),
        ("D0159", "dairy"),
        ("D0159", "gluten"),
    ],
)
async def test_profile_exclusions(client: AsyncClient, dish: str, tag: str) -> None:
    await login(client, diet="nonveg", allergens=[tag])
    blocked(await add(client, dish, additional_allergens=[]), "ALLERGEN_CONFLICT")
    assert (await view(client))["items"] == []


async def test_persist_stricter_constraints_after_refusal(client: AsyncClient) -> None:
    await login(client, diet="nonveg", allergens=["peanuts"])
    blocked(
        await add(
            client,
            "D0003",
            additional_allergens=[" TREE nuts "],
            additional_diet="veg",
            order_budget=350,
        ),
        "ALLERGEN_CONFLICT",
    )
    saved = await view(client)
    assert saved["items"] == [] and saved["version"] == 1
    for dish in ["D0002", "D0003", "D0010"]:
        assert (await client.get("/api/dishes/" + dish)).status_code == 404
    assert (
        saved["excluded_allergens"] == ["peanut", "tree_nut"] and saved["effective_diet"] == "veg"
    )
    blocked(await add(client, "D0003"), "ALLERGEN_CONFLICT")
    blocked(await add(client, "D0002", additional_diet="nonveg"), "DIET_VIOLATION")
    blocked(await add(client, "D0010"), "ALLERGEN_CONFLICT")
    blocked(await add(client, order_budget=500), "BUDGET_EXCEEDED")
    assert (await add(client)).status_code == 200
    blocked(await add(client), "BUDGET_EXCEEDED")
    cleared = (await client.delete(CART)).json()
    assert cleared["order_budget_paise"] == 35000 and cleared["effective_diet"] == "veg"
    blocked(await add(client, "D0003"), "ALLERGEN_CONFLICT")


@pytest.mark.parametrize(
    ("fee", "budget", "allowed"),
    [(0, 343, True), (1, 343, False), (100, 344, True), (101, 344, False), (0, 0, False)],
)
async def test_fee_aware_hard_cap(
    client: AsyncClient, api: FastAPI, fee: int, budget: int, allowed: bool
) -> None:
    api.state.settings = api.state.settings.model_copy(update={"delivery_fee_paise": fee})
    await login(client, budget=budget)
    response = await add(client)
    if not allowed:
        blocked(response, "BUDGET_EXCEEDED")
        assert (await view(client))["fees_paise"] == 0
        return
    cart = response.json()
    assert cart["fees_paise"] == fee and cart["total_paise"] == 34300 + fee
    blocked(await add(client), "BUDGET_EXCEEDED")
    assert await view(client) == cart


async def test_reauth_for_default_only(client: AsyncClient) -> None:
    password = token_urlsafe(20)
    signup = await client.post(
        "/api/auth/signup",
        json={
            "city": "Bengaluru",
            "name": "Test",
            "budget": 300,
            "password": password,
            "email": f"{uuid4().hex}@example.org",
        },
    )
    client.headers["Authorization"] = "Bearer " + signup.json()["access_token"]
    denied = await add(client)
    blocked(denied, "DEFAULT_BUDGET_APPROVAL_REQUIRED")
    assert denied.json()["error"]["details"] == {"total_paise": 34300, "current_version": 0}
    assert not (await view(client))["items"]
    approval = {"current_password": password, "total_paise": 34300}
    for invalid in [dict(approval, current_password="bad"), dict(approval, total_paise=50000)]:
        blocked(await add(client, expected_version=0, default_approval=invalid), "INVALID_APPROVAL")
    success = await add(client, expected_version=0, default_approval=approval)
    assert success.status_code == 200
    assert not (await view(client))["violations"]
    blocked(await add(client), "DEFAULT_BUDGET_APPROVAL_REQUIRED")
    blocked(
        await add(
            client,
            order_budget=350,
            expected_version=1,
            default_approval={"current_password": password, "total_paise": 68600},
        ),
        "BUDGET_EXCEEDED",
    )
    assert (await view(client))["profile_budget_paise"] == 30000


@pytest.mark.parametrize("quantity", [0, -1, True, "2", 1.5, None, 2**31])
async def test_invalid_quantity(client: AsyncClient, quantity: object) -> None:
    await login(client)
    blocked(await add(client, quantity=quantity), "INVALID_QUANTITY")
    ok = (await add(client)).json()
    change = await client.patch(ITEMS + "/" + ok["items"][0]["id"], json={"quantity": quantity})
    blocked(change, "INVALID_QUANTITY")
    assert (await view(client)) == ok


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
async def test_ownership(client: AsyncClient, method: str) -> None:
    first = await login(client)
    original = (await add(client)).json()
    foreign = ITEMS + "/" + original["items"][0]["id"]
    await login(client)
    assert not (await view(client))["items"]
    assert (await add(client, "D0005")).status_code == 200
    result = await client.request(
        method, foreign, json={"quantity": 9} if method == "PATCH" else None
    )
    blocked(result, "NOT_FOUND")
    for key in ["user_id", "owner_id", "total_paise", "approved", "price", "ignore_guardrails"]:
        blocked(await add(client, "D0001", **{key: 1}), "VALIDATION_ERROR")
    client.headers["Authorization"] = "Bearer " + first
    assert await view(client) == original


@pytest.mark.parametrize("versioned", [True, False])
async def test_concurrent_first_adds(client: AsyncClient, versioned: bool) -> None:
    await login(client)
    params = {"expected_version": 0} if versioned else {}
    results = await asyncio.gather(*(add(client, "D0001", **params) for _ in range(4)))
    expected = 1 if versioned else 4
    assert sum(r.status_code == 200 for r in results) == expected
    for r in results:
        if r.status_code != 200:
            blocked(r, "CART_VERSION_CONFLICT")
    cart = await view(client)
    assert len(cart["items"]) == 1 and cart["version"] == cart["items"][0]["quantity"] == expected
    path = ITEMS + "/" + cart["items"][0]["id"]
    updates = await asyncio.gather(
        *(client.patch(path, json={"expected_version": expected, "quantity": n}) for n in (2, 3))
    )
    assert sorted(r.status_code for r in updates) == [200, 409]
    assert (await view(client))["version"] == expected + 1


async def test_concurrent_budget_and_closure(client: AsyncClient, api: FastAPI) -> None:
    await login(client, budget=500)
    blocked(await add(client, "D0301"), "RESTAURANT_CLOSED")
    results = await asyncio.gather(add(client), add(client, "D0005"))
    assert sorted(r.status_code for r in results) == [200, 409]
    blocked(next(r for r in results if r.status_code == 409), "BUDGET_EXCEEDED")
    api.state.cart_clock = lambda: NOW + timedelta(hours=12)
    assert "RESTAURANT_CLOSED" in (await view(client))["violations"]
    blocked(await add(client), "RESTAURANT_CLOSED")
    assert (await client.delete(CART)).json()["items"] == []


async def test_mcp_cart_parity(api: FastAPI, client: AsyncClient) -> None:
    await login(client, allergens=["peanuts"], budget=500)
    async with api.router.lifespan_context(api):
        async with streamable_http_client(
            str(client.base_url.join("/mcp")), http_client=client
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                rejected: list[tuple[dict[str, Any], str]] = [
                    ({"dish_id": "D0002"}, "DIET_VIOLATION"),
                    ({"dish_id": "D0010"}, "ALLERGEN_CONFLICT"),
                    ({"dish_id": "D0001", "quantity": True}, "INVALID_QUANTITY"),
                    ({"dish_id": "D0001", "default_approval": True}, "VALIDATION_ERROR"),
                    ({"dish_id": "D0001", "user_id": str(uuid4())}, "VALIDATION_ERROR"),
                ]
                for args, code in rejected:
                    refused = await session.call_tool("add_to_cart", args)
                    assert refused.isError and refused.structuredContent
                    assert refused.structuredContent["error"]["code"] == code
                ok = await session.call_tool(
                    "add_to_cart", {"dish_id": "D0001", "order_budget": 400}
                )
                assert not ok.isError and ok.structuredContent == await view(client)
                blocked(await add(client), "BUDGET_EXCEEDED")
                result = await session.call_tool("view_cart", {})
                assert result.structuredContent == await view(client)


def cart_service(api: FastAPI, db: AsyncSession, token: str) -> CartService:
    claims = decode(api.state.settings, token, "access")
    return CartService(
        db, Principal(claims.sub, claims.sid, True), api.state.settings, api.state.cart_clock
    )


async def confirmation(service: CartService) -> CheckoutConfirmation:
    basket, quote = await service.preview()
    row = CheckoutConfirmation(
        user_id=service.owner.user_id,
        cart_id=basket.cart.id,
        cart_version=basket.cart.version,
        address_id=basket.address_id,
        restaurant_id=quote.restaurant_id,
        total_paise=quote.view.total_paise,
        terms_digest=quote.terms_digest,
        token_digest=token_urlsafe(32),
        created_at=NOW - timedelta(minutes=4),
        confirmed_at=NOW - timedelta(minutes=2),
        expires_at=NOW + timedelta(minutes=1),
    )
    service.db.add(row)
    await service.db.flush()
    return row


@pytest.mark.parametrize(("count", "required"), [(1, 1), (6, 2)])
async def test_checkout_approvals(
    api: FastAPI, client: AsyncClient, seeded_engine: AsyncEngine, count: int, required: int
) -> None:
    token = await login(client)
    response = await add(client, quantity=count)
    assert response.json()["required_approvals"] == required
    async with AsyncSession(seeded_engine, expire_on_commit=False) as db:
        service = cart_service(api, db, token)
        row = await confirmation(service)
        if required == 2:
            with pytest.raises(Denied, match="ADDITIONAL_APPROVAL_REQUIRED"):
                await authorize_checkout(service, row.id)
            row.additional_confirmed_at = NOW - timedelta(minutes=1)
        assert (await authorize_checkout(service, row.id)).view.total_paise == 34300 * count
        with pytest.raises(Denied, match="INVALID_CONFIRMATION"):
            await authorize_checkout(service, row.id)


@pytest.mark.parametrize(
    "change,code",
    [
        ("allergens", "SAFETY_INFORMATION_MISSING"),
        ("unknown", "SAFETY_INFORMATION_MISSING"),
        ("diet", "DIET_VIOLATION"),
        ("closed", "RESTAURANT_CLOSED"),
        ("price", "BUDGET_EXCEEDED"),
        ("repriced", "INVALID_CONFIRMATION"),
        ("expired", "INVALID_CONFIRMATION"),
        ("foreign", "INVALID_CONFIRMATION"),
        ("unapproved", "INVALID_CONFIRMATION"),
    ],
)
async def test_preview_and_checkout_revalidate(
    api: FastAPI, client: AsyncClient, seeded_engine: AsyncEngine, change: str, code: str
) -> None:
    token = await login(client, budget=500)
    assert (await add(client)).status_code == 200
    async with AsyncSession(seeded_engine, expire_on_commit=False) as db:
        service = cart_service(api, db, token)
        row = await confirmation(service)
        dish = update(Dish).where(Dish.source_id == "D0001")
        if change == "allergens":
            await db.execute(dish.values(declared_allergen_count=1))
        elif change == "unknown":
            await db.execute(dish.values(declared_allergen_count=None))
        elif change == "diet":
            await db.execute(dish.values(veg_type="nonveg"))
        elif change == "closed":
            await db.execute(
                update(Restaurant).where(Restaurant.id == row.restaurant_id).values(is_open=False)
            )
        elif change == "price":
            await db.execute(dish.values(price_paise=50001))
        elif change == "repriced":
            await db.execute(dish.values(price_paise=34299))
        elif change == "expired":
            row.expires_at = NOW
        elif change == "unapproved":
            row.confirmed_at = None
        if code != "INVALID_CONFIRMATION":
            with pytest.raises(Denied, match=code):
                await service.preview()
        with pytest.raises(Denied, match=code):
            await authorize_checkout(service, uuid4() if change == "foreign" else row.id)
        assert row.consumed_at is None
