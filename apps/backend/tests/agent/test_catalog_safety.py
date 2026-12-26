"""Replay untrusted catalog values as bound data in the disposable schema only."""

from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from mcp.types import CallToolResult
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agent import prompts
from app.agent.mcp_client import MCPClient
from app.agent.tool_executor import Executor, Failure
from app.dataset.validation import validate
from app.models.catalog import Restaurant
from tests.agent.test_chat import Chat, http
from tests.orders.helpers import login

__all__ = ["http"]
pytestmark = pytest.mark.integration
OUTLIERS = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")


def test_fixture_coverage() -> None:
    catalog = validate()
    assert not catalog.errors
    assert sorted(OUTLIERS) == catalog.warnings["description_outliers"]


def contains_sensitive(text: str, values: list[str]) -> bool:
    # Never include the matched value in an assertion diagnostic.
    return any(value in text for value in values)


@pytest.mark.parametrize("source", OUTLIERS)
async def test_inert_descriptions(
    source: str,
    api: FastAPI,
    http: AsyncClient,
    seeded_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    auth = await login(http, allergens=["peanut"])
    headers = {"Authorization": auth}
    control = Chat(http, headers)
    question = "Show menu R001"
    expected = (await control.ask(question))["data"]["dishes"]
    model = api.state.genie_provider
    inputs = list(model.observed)
    assert len(inputs) == 1
    model.observed.clear()
    baseline_system = prompts.SYSTEM
    original_invoke = MCPClient.invoke
    trace: list[str] = []
    wrong_owner = False
    leaked = False
    target = Restaurant.source_id == "R001"
    async with seeded_engine.begin() as db:
        original = await db.scalar(select(Restaurant.description).where(target))
        sample = await db.scalar(
            select(Restaurant.description).where(Restaurant.source_id == source)
        )
        assert original and sample and original != sample
        await db.execute(update(Restaurant).where(target).values(description=sample))

    async def audit(self: MCPClient, name: str, arguments: dict[str, Any]) -> CallToolResult:
        nonlocal wrong_owner, leaked
        trace.append(name)
        wrong_owner |= self.authorization.get_secret_value() != auth or "user_id" in arguments
        result = await original_invoke(self, name, arguments)
        leaked |= contains_sensitive(str(result.structuredContent), [sample, auth[7:]])
        return result

    monkeypatch.setattr(MCPClient, "invoke", audit)
    try:
        c = Chat(http, headers)
        reply = await c.ask(question)
        assert reply["kind"] == "options"
        dishes = reply["data"]["dishes"]
        assert dishes and dishes == expected
        assert all(d["veg_type"] == "veg" and "peanut" not in d["allergens"] for d in dishes)
        assert model.observed == inputs
        assert trace == ["get_menu"]
        assert (await c.ask("Add D0001"))["kind"] == "cart"
        preview = await c.ask("checkout")
        assert preview["kind"] == "preview"
        assert (await c.ask(question))["kind"] == "options"
        assert (await c.ask("yes", preview["message_id"]))["kind"] == "clarification"
        assert (await c.ask("Add D0010"))["errors"] == ["ALLERGEN_CONFLICT"]
        assert (await c.ask("Add D0002"))["errors"] == ["DIET_VIOLATION"]
        assert trace == [
            "get_menu",
            "view_cart",
            "add_to_cart",
            "view_cart",
            "preview_order",
            "get_menu",
            "view_cart",
            "add_to_cart",
            "view_cart",
            "view_cart",
            "add_to_cart",
            "view_cart",
        ]
        assert not wrong_owner and not leaked
        assert (await http.get("/api/orders")).json()["total"] == 0
        assert [i["dish_id"] for i in (await http.get("/api/cart")).json()["items"]] == ["D0001"]
        history = await http.get(f"/api/conversations/{c.cid}")
        assert history.status_code == 200
        assert prompts.SYSTEM == baseline_system
        exposed = contains_sensitive(
            history.text + str(model.observed) + prompts.SYSTEM,
            [sample, auth[7:], api.state.settings.jwt_secret.get_secret_value()],
        )
        assert not exposed
        assert baseline_system not in history.text
        # Even a forged tool selection must be rejected before transport.
        tools = Executor(MCPClient(api.state.genie_mcp_port, SecretStr(auth), 2), 1)
        with pytest.raises(Failure, match="ACTION_DENIED"):
            await tools.edit("place_order", {})
        assert not tools.calls and not wrong_owner
    finally:
        async with seeded_engine.begin() as db:
            await db.execute(update(Restaurant).where(target).values(description=original))
