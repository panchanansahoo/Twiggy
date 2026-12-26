"""Synthetic conversations through the real LangGraph and authenticated MCP path."""

from typing import Any

import pytest
from httpx import AsyncClient
from mcp.types import CallToolResult

from app.agent.mcp_client import MCPClient
from tests.agent.test_chat import Chat, http, token

__all__ = ["http"]
pytestmark = pytest.mark.integration


async def cart(c: Chat) -> list[tuple[str, int]]:
    response = await c.http.get("/api/cart", headers=c.headers)
    assert response.status_code == 200
    return [(line["dish_id"], line["quantity"]) for line in response.json()["items"]]


@pytest.mark.parametrize(
    "restriction",
    [
        "without meat or peanuts",
        "with no spice and peanuts",
        "I have a peanut allergy. Avoid dairy.",
    ],
)
async def test_compound_exclusions(http: AsyncClient, restriction: str) -> None:
    c = Chat(http, await token(http))
    reply = await c.ask(f"Add D0010 {restriction}")
    assert reply["errors"] == ["ALLERGEN_CONFLICT"]
    assert not await cart(c)
    await c.ask("What is the total?")
    assert (await c.ask("Add D0010"))["errors"] == ["ALLERGEN_CONFLICT"]
    assert not await cart(c)


@pytest.mark.parametrize(
    "request_text",
    [
        "Add the first or second one",
        "Add option 1 or option 2",
        "Replace D0001 with D0005 or D0010",
        "Make it two or three",
    ],
)
async def test_ambiguous_edit(http: AsyncClient, request_text: str) -> None:
    c = Chat(http, await token(http))
    assert (await c.ask("Add D0001"))["kind"] == "cart"
    assert len((await c.ask("Show menu R001"))["data"]["dishes"]) >= 2
    reply = await c.ask(request_text)
    assert reply["kind"] == "clarification" and reply["message"].count("?") == 1
    assert await cart(c) == [("D0001", 1)]


async def test_no_stale_candidates(http: AsyncClient) -> None:
    c = Chat(http, await token(http))
    assert (await c.ask("Show menu R001"))["data"]["dishes"]
    empty = await c.ask("Show menu R001 under ₹1")
    assert empty["kind"] == "clarification" and empty["message"].count("?") == 1
    assert (await c.ask("Add the first one"))["kind"] == "clarification"
    assert not await cart(c)


async def test_interrupted_receipt(http: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    real = MCPClient.invoke
    attempts = 0

    async def drop_receipt(self: MCPClient, name: str, arguments: dict[str, Any]) -> CallToolResult:
        nonlocal attempts
        result = await real(self, name, arguments)
        if name == "place_order":
            attempts += 1
            assert not result.isError
            raise TimeoutError
        return result

    monkeypatch.setattr(MCPClient, "invoke", drop_receipt)
    c = Chat(http, await token(http))
    await c.ask("Add D0001")
    review = await c.ask("checkout")
    assert review["kind"] == "preview"
    reply = await c.ask("yes", review["message_id"])
    assert reply["errors"] == ["OUTCOME_UNKNOWN"]
    assert (await c.ask("yes", review["message_id"]))["kind"] == "clarification"
    assert attempts == 1
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 1


async def test_clarification_never_pays(http: AsyncClient) -> None:
    c = Chat(http, await token(http))
    await c.ask("add D0001")
    original = await c.ask("checkout")
    assert original["kind"] == "preview"
    clarification = await c.ask("yes")  # No binding to the displayed message.
    assert "APPROVAL_MISMATCH" in clarification["errors"]
    fresh = await c.ask("yes", clarification["message_id"])
    assert fresh["kind"] == "preview" and fresh["message_id"] != original["message_id"]
    assert (await c.ask("no", fresh["message_id"]))["kind"] == "declined"
    assert (await c.ask("yes", fresh["message_id"]))["kind"] == "clarification"
    assert await cart(c) == [("D0001", 1)]
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 0
