"""Check a Twiggy API host with disposable users and the official MCP client."""

import argparse
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

REQUIRED = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


class CheckError(Exception):
    """Only fixed diagnostic labels are safe to print."""


def check(ok: object, label: str) -> None:
    if not ok:
        raise CheckError(label)


@asynccontextmanager
async def user(base: str, city: str) -> AsyncIterator[tuple[httpx.AsyncClient, ClientSession]]:
    profile = {"city": city, "diet": "veg", "allergens": ["peanuts"], "budget": 1500}
    async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=60) as http:
        issued = await http.post("/api/eval/token", json=profile)
        check(issued.status_code == 200 and set(issued.json()) == {"token"}, "issue token")
        http.headers["Authorization"] = "Bearer " + issued.json()["token"]
        try:
            async with streamable_http_client(base + "/mcp", http_client=http) as (read, write, _):
                async with ClientSession(read, write) as client:
                    info = await client.initialize()
                    check(info.serverInfo.name == "Twiggy Genie", "unexpected MCP server")
                    yield http, client
        finally:
            check((await http.post("/api/auth/logout")).status_code == 204, "revoke token")


async def call(client: ClientSession, name: str, **args: Any) -> dict[str, Any]:
    result = await client.call_tool(name, args)
    if result.isError or not isinstance(result.structuredContent, dict):
        raise CheckError(name)
    return result.structuredContent


async def wait_ready(public: httpx.AsyncClient, *, delay: float = 5) -> None:
    """Only repeat the read-only probe while a sleeping API starts up."""
    async with asyncio.timeout(110):
        for attempt in range(16):
            if attempt:
                await asyncio.sleep(delay)
            try:
                response = await public.get("/ready", timeout=25)
            except (httpx.TimeoutException, httpx.NetworkError):
                continue
            if response.status_code in {502, 503, 504}:
                continue
            check(response.status_code == 200, f"readiness HTTP {response.status_code}")
            if "application/json" not in response.headers.get("content-type", ""):
                continue
            data = response.json()
            if data.get("status") == "ready" and data.get("database") == "ok":
                print(f"Readiness verified after {attempt + 1} probe(s).")
                return
        raise CheckError("API or database did not become ready")


async def verify(base: str, city: str, checkout: bool, chat: bool) -> None:
    parts = urlsplit(base)
    check(
        parts.hostname
        and (
            parts.scheme == "https"
            or (parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1"})
        )
        and not parts.username
        and not parts.password
        and base == f"{parts.scheme}://{parts.netloc}",
        "use an HTTPS API origin or local loopback address",
    )
    async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=100) as public:
        await wait_ready(public)
        check((await public.post("/mcp")).status_code == 401, "missing bearer")
    async with user(base, city) as (http, client), user(base, city) as (other, second):
        denied = await http.post("/mcp", headers={"Origin": "https://invalid.example.org"})
        check(denied.status_code == 403, "unexpected origin accepted")
        tools = {t.name: t for t in (await client.list_tools()).tools}
        check(REQUIRED <= tools.keys(), "missing required tools")
        check(all(t.inputSchema and t.outputSchema for t in tools.values()), "tool schemas")
        check("confirmation_id" in tools["place_order"].inputSchema["required"], "confirmation")
        print(f"Ready. Auth checks passed. Found {len(tools)} typed tools.")
        if chat:
            response = await other.post("/api/chat", json={"message": "Show vegetarian food"})
            check(response.status_code == 200, f"chat HTTP {response.status_code}")
            answer = response.json()
            print("Chat mode:", answer["metrics"]["mode"], "reply:", answer["kind"])
            check(answer["kind"] in {"options", "clarification"}, "chat discovery")
        page = await call(client, "search_restaurants", open_now=True, veg=True, limit=5)
        check(page["restaurants"], "no open venues for this city and profile")
        venue = page["restaurants"][0]["restaurant_id"]
        menu = await call(client, "get_menu", restaurant_id=venue, open_now=True)
        candidates = [d for d in menu["dishes"] if d["eligible"] and d["available"]]
        check(candidates, "no eligible menu items")
        dish = candidates[0]
        check(dish["veg"] and not {"peanut", "peanuts"}.intersection(dish["allergens"]), "diet")
        check(not (await call(client, "view_cart"))["items"], "fresh cart")
        if not checkout:
            print("Discovery passed. Simulated checkout skipped.")
            return
        await call(client, "add_to_cart", dish_id=dish["dish_id"], quantity=1, expected_version=0)
        cart = await call(client, "view_cart")
        check(len(cart["items"]) == 1 and cart["items"][0]["dish_id"] == dish["dish_id"], "cart")
        check(not (await call(second, "view_cart"))["items"], "cart isolation")
        review = await call(client, "preview_order", expected_version=cart["version"])
        check(
            review["items"] == cart["items"]
            and review["total_paise"] == cart["total_paise"]
            and 0 < cart["total_paise"] <= 150000
            and not review["requires_additional_confirmation"],
            "unexpected checkout terms",
        )
        order = await call(
            client,
            "place_order",
            confirmation_id=review["confirmation_id"],
            action="approve",
            idempotency_key="smoke-place",
        )
        check(order["status"] == "placed", "placement")
        oid = order["order_id"]
        tracked = await call(client, "track_order", order_id=oid)
        check(tracked["history"][0]["status"] == "PLACED", "journal")
        cancelled = await call(client, "cancel_order", order_id=oid)
        check(cancelled["status"] == "CANCELLED", "cancellation")
        forbidden = await second.call_tool("track_order", {"order_id": oid})
        check(
            forbidden.isError
            and forbidden.structuredContent
            and forbidden.structuredContent["error"]["code"] == "NOT_FOUND",
            "order isolation",
        )
        check((await http.get("/api/orders")).json()["total"] == 1, "persisted order")
        print("All eight required tools passed. One simulated order placed and cancelled.")


def reason(error: Exception) -> str:
    if isinstance(error, ExceptionGroup):
        return ", ".join(reason(item) for item in error.exceptions)
    return str(error) if isinstance(error, CheckError) else type(error).__name__


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("api_origin")
    parser.add_argument("--city", default="Bengaluru")
    parser.add_argument(
        "--simulate-checkout",
        action="store_true",
        help="Place and immediately cancel one synthetic Twiggy test order",
    )
    parser.add_argument("--chat", action="store_true", help="Use one hosted chat turn")
    args = parser.parse_args()
    try:
        asyncio.run(
            verify(args.api_origin.rstrip("/"), args.city, args.simulate_checkout, args.chat)
        )
    except Exception as error:
        raise SystemExit("Check failed: " + reason(error)) from None
