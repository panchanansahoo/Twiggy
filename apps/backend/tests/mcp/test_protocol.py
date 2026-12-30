"""Exercise the SDK against FastAPI and PostgreSQL across actual HTTP sockets."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from io import StringIO
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tests.loopback import running_api
from tests.mcp import TOOLS

pytestmark = pytest.mark.integration


@pytest.fixture
async def url(api: FastAPI) -> AsyncIterator[str]:
    async with running_api(api) as endpoint:
        yield endpoint


async def issue(url: str, **changes: object) -> str:
    body = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanuts"], "budget": 3000, **changes}
    async with httpx.AsyncClient(base_url=url, trust_env=False) as client:
        result = await client.post("/api/eval/token", json=body)
        assert result.status_code == 200
        return "Bearer " + str(result.json()["token"])


@asynccontextmanager
async def connected(
    url: str, bearer: str
) -> AsyncIterator[tuple[ClientSession, httpx.AsyncClient]]:
    headers = {"Authorization": bearer, "Origin": "http://localhost:3000"}
    async with httpx.AsyncClient(headers=headers, trust_env=False, follow_redirects=False) as http:
        async with streamable_http_client(url + "/mcp", http_client=http) as (
            read,
            write,
            session_id,
        ):
            async with ClientSession(read, write) as client:
                answer = await client.initialize()
                assert answer.serverInfo.name == "Twiggy Genie"
                assert answer.serverInfo.version == "1.0.0"
                assert answer.capabilities.tools is not None
                assert answer.instructions and "checkout_url" in answer.instructions
                assert session_id() is None
                yield client, http


async def call_with_text(
    client: ClientSession, name: str, *, error: str | None = None, **args: Any
) -> tuple[dict[str, Any], dict[str, Any]]:
    result = await client.call_tool(name, args)
    body = result.structuredContent
    assert body is not None, name
    assert result.isError == (error is not None), (name, body.get("error"))
    if error:
        assert body["error"]["code"] == error
    text = result.content[0]
    assert text.type == "text"
    assert "Bearer " not in text.text
    parsed_text: dict[str, Any] = json.loads(text.text)
    for private in ("confirmation_id", "challenge_id", "delivery_address", "offer_id"):
        assert private not in parsed_text
    return body, parsed_text


async def call(
    client: ClientSession, name: str, *, error: str | None = None, **args: Any
) -> dict[str, Any]:
    body, _ = await call_with_text(client, name, error=error, **args)
    return body


def _has_schema_title(node: object) -> bool:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "title":
                return True
            if key in ("properties", "$defs") and isinstance(value, dict):
                # Property names like ConversationSummaryView.title are data fields, not metadata.
                if any(_has_schema_title(spec) for spec in value.values()):
                    return True
            elif _has_schema_title(value):
                return True
    elif isinstance(node, list):
        return any(_has_schema_title(item) for item in node)
    return False


async def test_sdk_end_to_end(url: str, log_stream: StringIO) -> None:
    token = await issue(url)
    async with connected(url, token) as (client, http):
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert set(tools) == TOOLS
        for tool in tools.values():
            assert tool.description and tool.inputSchema["additionalProperties"] is False
            assert "user_id" not in tool.inputSchema["properties"]
            assert tool.outputSchema and tool.outputSchema["type"] == "object"
            assert not _has_schema_title(tool.inputSchema)
            assert not _has_schema_title(tool.outputSchema)
        assert "confirmation_id" in tools["place_order"].inputSchema["required"]
        expected_ui_meta = {"ui": {"visibility": ["app"], "resourceUri": "ui://twiggy/checkout"}}
        assert tools["preview_order"].meta == expected_ui_meta
        assert tools["place_order"].meta == expected_ui_meta
        resources = (await client.list_resources()).resources
        assert len(resources) == 1
        assert str(resources[0].uri) == "ui://twiggy/checkout"
        assert resources[0].mimeType == "text/html;profile=mcp-app"
        app_read = await client.read_resource(resources[0].uri)
        assert app_read.contents[0].mimeType == "text/html;profile=mcp-app"
        assert "default_approval" not in tools["add_to_cart"].inputSchema["properties"]
        page = await call(
            client, "search_restaurants", city="Bengaluru", veg=True, open_now=True, limit=2
        )
        venue = page["restaurants"][0]
        assert venue["is_open"] and venue["matching_dishes"]
        menu = await call(client, "get_menu", restaurant_id=venue["restaurant_id"], open_now=True)
        dish = menu["dishes"][0]
        assert dish["eligible"] and dish["available"] and dish["veg"]
        assert dish["dish_id"] == venue["matching_dishes"][0]["dish_id"]
        assert "peanuts" not in dish["allergens"] and dish["prep_minutes"] > 0
        assert "description" not in json.dumps([page, menu])
        assert dish["price"] * 100 == dish["price_paise"]
        await call(client, "add_to_cart", dish_id=dish["dish_id"], quantity=1, expected_version=0)
        cart, cart_text = await call_with_text(client, "view_cart")
        assert UUID(cart["cart_id"]) and cart["cart_version"] == cart["version"] == 1
        assert cart["restaurant"]["id"] == venue["id"]
        assert cart["total_paise"] == dish["price_paise"] and cart["eta_minutes"] > 0
        assert (await http.get(url + "/api/cart")).json() == cart
        assert cart_text["checkout_url"] == "http://localhost:3000/checkout"
        assert "next_action" in cart_text
        assert "checkout_url" not in cart
        review, review_text = await call_with_text(
            client, "preview_order", expected_version=1, idempotency_key="review"
        )
        assert review["items"] == cart["items"] and review["expires_at"]
        assert review["delivery_address"]["city"] == "Bengaluru"
        assert review_text["checkout_url"] == "http://localhost:3000/checkout"
        assert "next_action" in review_text
        assert "checkout_url" not in review
        args = {"confirmation_id": review["confirmation_id"], "idempotency_key": "submit"}
        order = await call(client, "place_order", **args)
        assert order["status"] == "placed"
        assert await call(client, "place_order", **args) == order
        assert (
            await http.post(
                url + "/api/orders/place",
                headers={"Idempotency-Key": "submit"},
                json={"confirmation_id": args["confirmation_id"]},
            )
        ).json() == order
        oid = order["order_id"]
        current = await call(client, "track_order", order_id=oid)
        assert current["status"] == "PLACED" and current["history"][0]["sequence"] == 1
        assert current["estimated_delivery_time"] == order["estimated_delivery_time"]
        cancelled = await call(client, "cancel_order", order_id=oid)
        assert cancelled["status"] == "CANCELLED"
        assert [e["status"] for e in cancelled["history"]] == ["PLACED", "CANCELLED"]
        assert await call(client, "cancel_order", order_id=oid) == cancelled
        assert not (await call(client, "view_cart"))["items"]
        logs = log_stream.getvalue()
        assert token not in logs
        assert args["confirmation_id"] not in logs
        assert '"event":"mcp.tool_completed"' in logs
        assert '"tool_name":"search_restaurants"' in logs
        assert '"outcome_code":"OK"' in logs


async def test_strict_filters_and_offsets(url: str) -> None:
    async with connected(url, await issue(url)) as (client, http):
        full = await call(client, "search_restaurants", limit=50)
        sub = await call(client, "search_restaurants", limit=2, offset=1)
        assert len(full["restaurants"]) >= 3
        assert sub["restaurants"] == full["restaurants"][1:3]
        all_items = await call(client, "get_menu", restaurant_id="R001")
        part = await call(client, "get_menu", restaurant_id="R001", offset=1, limit=2)
        assert part["dishes"] == all_items["dishes"][1:3]
        d = next(d for d in all_items["dishes"] if d["id"] == "D0001")
        venue = all_items["restaurant"]
        params = dict(
            query=d["name"].swapcase(),
            city="bengaluru",
            cuisine=venue["cuisine"],
            diet="veg",
            veg=True,
            max_price=d["price"],
            min_rating=0,
            max_eta_minutes=d["eta_minutes"],
            spice_level=d["spice_level"],
            exclude_allergens=[" Peanut "],
            open_now=True,
            limit=50,
            offset=0,
        )
        matched = await call(client, "search_restaurants", **params)
        assert "D0001" in {
            item["dish_id"] for r in matched["restaurants"] for item in r["matching_dishes"]
        }
        filtered = await call(client, "get_menu", restaurant_id="R001", **params)
        assert d in filtered["dishes"]
        assert (await call(client, "get_menu", restaurant_id="R001", max_price=0))[
            "no_match_reasons"
        ]
        rest = (await http.get(url + "/api/restaurants/R001/menu?page_size=50")).json()
        assert [x["dish_id"] for x in all_items["dishes"]] == [x["id"] for x in rest["dishes"]]
        await call(client, "get_menu", restaurant_id="R999", error="NOT_FOUND")
        for bad in (
            {"city": "invalid"},
            {"veg": "false"},
            {"limit": 0},
            {"offset": -1},
            {"max_price": -1},
            {"spice_level": 6},
            {"exclude_allergens": ["unknown"]},
        ):
            await call(client, "search_restaurants", error="VALIDATION_ERROR", **bad)


async def test_cart_edits_and_denials(url: str) -> None:
    async with connected(url, await issue(url, allergens=[])) as (client, _):
        for tool in sorted(TOOLS):
            await call(client, tool, user_id=str(uuid4()), error="VALIDATION_ERROR")
        await call(client, "not_a_tool", error="UNKNOWN_TOOL")
        await call(client, "preview_order", error="EMPTY_CART")
        await call(client, "place_order", error="VALIDATION_ERROR")
        await call(
            client, "place_order", confirmation_id="not-issued", error="INVALID_CONFIRMATION"
        )
        await call(client, "add_to_cart", dish_id="D0002", error="DIET_VIOLATION")
        await call(client, "add_to_cart", dish_id="D0001", quantity=False, error="INVALID_QUANTITY")
        cart = await call(client, "add_to_cart", dish_id="D0001", quantity=1, order_budget=900)
        line = cart["items"][0]["id"]
        await call(client, "update_cart_item", item_id=line, quantity=3, error="BUDGET_EXCEEDED")
        after = await call(client, "update_cart_item", item_id=line, quantity=2, expected_version=1)
        assert after["items"][0]["quantity"] == 2
        await call(
            client,
            "remove_from_cart",
            item_id=line,
            expected_version=1,
            error="CART_VERSION_CONFLICT",
        )
        await call(
            client, "replace_cart_item", item_id=line, dish_id="D0002", error="DIET_VIOLATION"
        )
        replaced = await call(client, "replace_cart_item", item_id=line, dish_id="D0010")
        assert replaced["items"][0]["dish_id"] == "D0010" and replaced["items"][0]["quantity"] == 2
        empty = await call(client, "remove_from_cart", item_id=line)
        assert not empty["items"] and empty["cart_id"] != cart["cart_id"]
        await call(client, "add_to_cart", dish_id="D0001", additional_allergens=["peanuts"])
        await call(client, "add_to_cart", dish_id="D0010", error="ALLERGEN_CONFLICT")
        cleared = await call(client, "clear_cart")
        assert cleared["order_budget_paise"] == 90000 and not cleared["items"]
        assert await call(client, "view_cart") == cleared


async def test_simultaneous_owners_and_per_request_identity(url: str) -> None:
    token_a, token_b = await asyncio.gather(issue(url), issue(url))
    assert token_a != token_b
    async with connected(url, token_a) as (a, ha), connected(url, token_b) as (b, _):
        cart_a, cart_b = await asyncio.gather(
            call(a, "add_to_cart", dish_id="D0001"),
            call(b, "add_to_cart", dish_id="D0001", quantity=2),
        )
        assert cart_a["cart_id"] != cart_b["cart_id"]
        await call(a, "remove_from_cart", item_id=cart_b["items"][0]["id"], error="NOT_FOUND")
        # Same initialized SDK client, different credential on the next HTTP request.
        ha.headers["Authorization"] = token_b
        assert await call(a, "view_cart") == cart_b
        ha.headers["Authorization"] = token_a
        assert await call(a, "view_cart") == cart_a
        x, y = await asyncio.gather(
            call(a, "preview_order", idempotency_key="same"),
            call(b, "preview_order", idempotency_key="same"),
        )
        assert x["confirmation_id"] != y["confirmation_id"]
        await call(
            b, "place_order", confirmation_id=x["confirmation_id"], error="INVALID_CONFIRMATION"
        )
        order = await call(a, "place_order", confirmation_id=x["confirmation_id"])
        await call(
            a, "place_order", confirmation_id=x["confirmation_id"], error="CONFIRMATION_REUSED"
        )
        for name in ("track_order", "cancel_order"):
            await call(b, name, order_id=order["order_id"], error="NOT_FOUND")
        assert (await call(a, "track_order", order_id=order["order_id"]))["status"] == "PLACED"
        assert await call(b, "view_cart") == cart_b
        declined = await call(
            b, "place_order", confirmation_id=y["confirmation_id"], action="decline"
        )
        assert declined == {"status": "declined"}
        assert await call(b, "view_cart") == cart_b


async def test_extra_approval_and_modified_review(url: str, log_stream: StringIO) -> None:
    async with connected(url, await issue(url)) as (client, http):
        cart = await call(client, "add_to_cart", dish_id="D0001", quantity=6)
        review = await call(client, "preview_order")
        assert review["requires_additional_confirmation"]
        cid = review["confirmation_id"]
        first, first_text = await call_with_text(
            client, "place_order", confirmation_id=cid, idempotency_key="first"
        )
        assert first["status"] == "additional_confirmation_required"
        assert first_text["checkout_url"] == "http://localhost:3000/checkout"
        assert "next_action" in first_text
        assert "checkout_url" not in first
        assert (
            await call(client, "place_order", confirmation_id=cid, idempotency_key="first") == first
        )
        assert (await http.get(url + "/api/orders")).json()["total"] == 0
        assert (await call(client, "view_cart")) == cart
        await call(client, "place_order", confirmation_id=cid, error="ADDITIONAL_APPROVAL_REQUIRED")
        await call(
            client, "place_order", confirmation_id=cid, approved=True, error="VALIDATION_ERROR"
        )
        await call(
            client,
            "place_order",
            confirmation_id=cid,
            challenge_id="wrong",
            approved_total_paise=cart["total_paise"],
            error="INVALID_CHALLENGE",
        )
        approval = dict(
            confirmation_id=cid,
            challenge_id=first["challenge_id"],
            approved_total_paise=cart["total_paise"],
            idempotency_key="second",
        )
        receipt = await call(client, "place_order", **approval)
        assert receipt["status"] == "placed"
        assert await call(client, "place_order", **approval) == receipt
        assert (
            cid not in log_stream.getvalue() and first["challenge_id"] not in log_stream.getvalue()
        )
        assert (await http.get(url + "/api/orders")).json()["total"] == 1
        await call(client, "add_to_cart", dish_id="D0001")
        stale = await call(client, "preview_order")
        await call(client, "clear_cart")
        await call(
            client,
            "place_order",
            confirmation_id=stale["confirmation_id"],
            error="CART_VERSION_CONFLICT",
        )


async def test_unauthorized_sdk_and_http_boundary(url: str) -> None:
    # Check the actual HTTP status on the SDK's own initialize request.
    statuses: list[int] = []

    async def record(response: httpx.Response) -> None:
        statuses.append(response.status_code)

    async with httpx.AsyncClient(trust_env=False, event_hooks={"response": [record]}) as http:
        try:
            async with streamable_http_client(url + "/mcp", http_client=http) as (read, write, _):
                async with ClientSession(read, write) as client:
                    await client.initialize()
                    pytest.fail("unauthenticated initialization succeeded")
        except* httpx.HTTPStatusError as exc:
            assert exc.exceptions
        assert statuses == [401]
        valid = await issue(url)
        for method in ("POST", "GET", "DELETE"):
            for incoming in ({}, {"Authorization": "Bearer malformed"}):
                response = await http.request(method, url + "/mcp", headers=incoming)
                assert response.status_code == 401
                assert response.headers["www-authenticate"] == "Bearer"
                assert not response.is_redirect
        auth = {"Authorization": valid}
        bad = await http.post(
            url + "/mcp", headers={**auth, "Origin": "https://invalid.example.org"}
        )
        assert bad.status_code == 403
        duplicate_origin = await http.post(
            url + "/mcp",
            headers=[
                ("Authorization", valid),
                ("Origin", "http://localhost:3000"),
                ("Origin", "http://localhost:3000"),
            ],
        )
        assert duplicate_origin.status_code == 403
        wrong_host = await http.post(
            url + "/mcp", headers={**auth, "Host": "other.example.org"}, json={}
        )
        assert wrong_host.status_code == 421
        duplicate = await http.post(url + "/mcp", headers=[("Authorization", valid)] * 2)
        assert duplicate.status_code == 401
        assert (await http.post(url + "/mcp?user_id=ignored")).status_code == 400
        assert (await http.post(url + "/mcp?user_id=ignored", headers=auth)).status_code == 400
        oversize = await http.post(
            url + "/mcp",
            headers={**auth, "Content-Type": "application/json"},
            content=b"{" + b"a" * 262_144 + b"}",
        )
        assert oversize.status_code == 413

        async def huge_chunks() -> AsyncIterator[bytes]:
            yield b"{"
            for _ in range(17):
                yield b" " * 16_384
            yield b"}"

        chunked = await http.post(
            url + "/mcp",
            headers={**auth, "Content-Type": "application/json"},
            content=huge_chunks(),
        )
        assert chunked.status_code == 413
        assert (await http.post(url + "/api/auth/logout", headers=auth)).status_code == 204
        assert (await http.post(url + "/mcp", headers=auth)).status_code == 401


async def test_turn_scoped_mcp_client_reuses_and_recovers(url: str) -> None:
    from urllib.parse import urlsplit

    from pydantic import SecretStr

    from app.agent.mcp_client import MCPClient

    port = urlsplit(url).port
    assert port is not None
    bearer = await issue(url)
    client = MCPClient(port, SecretStr(bearer), 5)
    # Standalone one-shot call outside async with remains supported.
    standalone = await client.invoke("view_cart", {})
    assert not standalone.isError and client._session is None

    async with client:
        first = await client.invoke("view_cart", {})
        assert not first.isError and client._session is not None
        worker_one = client._session[1]
        second = await client.invoke("search_restaurants", {"limit": 1})
        assert not second.isError and client._session is not None
        assert client._session[1] is worker_one
        # Simulate a broken session; the next call must recover with a fresh worker.
        worker_one.cancel()
        await asyncio.gather(worker_one, return_exceptions=True)
        recovered = await client.invoke("view_cart", {})
        assert not recovered.isError and client._session is not None
        assert client._session[1] is not worker_one
    assert client._session is None


async def test_turn_scoped_mcp_client_asgi_transport(api: FastAPI) -> None:
    from pydantic import SecretStr

    from app.agent.mcp_client import MCPClient

    async with api.router.lifespan_context(api):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api, client=("127.0.0.1", 0)),
            base_url="http://127.0.0.1:8000",
            trust_env=False,
        ) as http:
            issued = await http.post(
                "/api/eval/token",
                json={"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 3000},
            )
            assert issued.status_code == 200
            bearer = "Bearer " + str(issued.json()["token"])
        client = MCPClient(8000, SecretStr(bearer), 5, asgi_app=api)
        async with client:
            first = await client.invoke("view_cart", {})
            assert not first.isError
            second = await client.invoke("search_restaurants", {"limit": 1})
            assert not second.isError
        assert client._session is None
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api, client=("127.0.0.1", 0)),
            base_url="http://127.0.0.1:8000",
            trust_env=False,
        ) as http:
            dup_len = await http.post(
                "/mcp",
                headers=[
                    ("Authorization", bearer),
                    ("Content-Type", "application/json"),
                    ("Content-Length", "2"),
                    ("Content-Length", "2"),
                ],
                content=b"{}",
            )
            assert dup_len.status_code == 400
            bad_len = await http.post(
                "/mcp",
                headers={
                    "Authorization": bearer,
                    "Content-Type": "application/json",
                    "Content-Length": "abc",
                },
            )
            assert bad_len.status_code == 400
            unicode_len = await http.post(
                "/mcp",
                headers=[
                    (b"authorization", bearer.encode("ascii")),
                    (b"content-type", b"application/json"),
                    (b"content-length", b"\xb2"),
                ],
            )
            assert unicode_len.status_code == 400
