"""Consent-gated alternative recommendation regressions through real LangGraph and MCP."""

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.agent.test_chat import Chat, http, token
from tests.schedule import open_active_venues

__all__ = ["http"]
pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(scope="module", loop_scope="module", autouse=True)
async def alternatives_menu(seeded_engine: AsyncEngine) -> None:
    # Mumbai and Chennai venues are all closed from 02:00-10:00 IST; keep active
    # venues open in this disposable schema so consent recovery runs at any hour.
    await open_active_venues(seeded_engine)


@pytest.mark.parametrize(
    ("reply_text", "expected_prefix"),
    [
        ("yes, show alternatives", "Here are eligible alternatives within your limits:"),
        ("sure", "Here are eligible alternatives within your limits:"),
        ("haan dikhao", "Aapki limits mein yeh doosre options hain:"),
        ("হ্যাঁ দেখান", "আপনার শর্ত মেনে অন্য বিকল্পগুলো:"),
    ],
)
async def test_consent_gated_alternatives_preserve_limits(
    http: AsyncClient, reply_text: str, expected_prefix: str
) -> None:
    issued = await http.post(
        "/api/eval/token",
        json={"city": "Mumbai", "diet": "veg", "allergens": ["tree_nut"], "budget": 500},
    )
    tok = issued.raise_for_status().json()["token"]
    c = Chat(http, {"Authorization": f"Bearer {tok}"})
    ask = await c.ask("Show desserts under 150 without tree nuts")
    assert ask["kind"] == "clarification" and ask["message"].count("?") == 1
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 0

    alts = await c.ask(reply_text)
    assert alts["kind"] == "options"
    assert alts["data"].get("alternatives") is True
    assert alts["message"].startswith(expected_prefix)
    dishes = alts["data"]["dishes"]
    assert dishes
    for d in dishes:
        assert d["veg_type"] == "veg"
        assert "tree_nut" not in d["allergens"]
        assert d["price_paise"] < 15000
    assert (await http.get("/api/cart", headers=c.headers)).json()["items"] == []
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 0


async def test_alternative_decline_and_unsafe_consent_never_broaden_or_order(
    http: AsyncClient,
) -> None:
    issued = await http.post(
        "/api/eval/token",
        json={"city": "Bengaluru", "diet": "nonveg", "allergens": ["peanut"], "budget": 500},
    )
    tok = issued.raise_for_status().json()["token"]
    c = Chat(http, {"Authorization": f"Bearer {tok}"})
    ask = await c.ask("Order recommendation from Spice House 7")
    assert ask["kind"] == "clarification" and ask["message"].count("?") == 1

    blocked = await c.ask("yes and order it")
    assert blocked["kind"] == "clarification"
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 0

    # Ask again, then explicitly decline.
    ask2 = await c.ask("Order recommendation from Spice House 7")
    assert ask2["kind"] == "clarification"
    declined = await c.ask("no thanks")
    assert declined["kind"] == "declined"
    assert (await http.get("/api/cart", headers=c.headers)).json()["items"] == []
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 0

    # Binding reply_to on an unrelated message ID must never broaden.
    ask3 = await c.ask("Order recommendation from Spice House 7")
    assert ask3["kind"] == "clarification"
    bound = await c.ask("yes", ask3["message_id"])
    assert bound["kind"] == "clarification"
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 0


async def test_allergen_conflict_triggers_consent_gated_recovery(http: AsyncClient) -> None:
    issued = await http.post(
        "/api/eval/token",
        json={"city": "Chennai", "diet": "nonveg", "allergens": ["egg"], "budget": 500},
    )
    tok = issued.raise_for_status().json()["token"]
    c = Chat(http, {"Authorization": f"Bearer {tok}"})
    ask = await c.ask("Show egg fried rice")
    assert ask["kind"] == "clarification" and ask["message"].count("?") == 1
    alts = await c.ask("other options")
    assert alts["kind"] == "options"
    assert alts["data"].get("alternatives") is True
    assert alts["data"]["dishes"]
    assert all("egg" not in d["allergens"] for d in alts["data"]["dishes"])
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 0
    assert (await token(http)) != c.headers


async def test_bengali_peanut_exclusion_before_spicy_is_preserved(http: AsyncClient) -> None:
    from uuid import uuid4

    from app.agent import constraints, language, planner
    from app.agent.state import Memory

    parsed = language.parse("চিনাবাদাম ছাড়া ঝাল নিরামিষ খাবার ৪০০ টাকার মধ্যে দেখাও")
    assert parsed.language == "bn"
    assert "peanut-free" in parsed.text
    assert "mild" not in parsed.text
    m = Memory(authenticated_user=uuid4(), conversation_id=uuid4())
    constraints.merge(m, parsed.text)
    assert "peanut" in m.temporary_allergen_restrictions
    assert m.temporary_diet_restrictions == "veg"
    assert m.budget == 400
    assert m.preferred_spice_level == 4

    # Also check English suffix allergy declarations don't become search keywords.
    for text, tags in [
        ("I have peanut & dairy allergy, show veg options under 400", ["dairy", "peanut"]),
        ("gluten/soy allergy, show vegetarian food under 400", ["gluten", "soy"]),
    ]:
        mem = Memory(authenticated_user=uuid4(), conversation_id=uuid4())
        r = language.parse(text)
        constraints.merge(mem, r.text)
        planner.search_terms(mem, r.text, None)
        assert mem.temporary_allergen_restrictions == tags
        assert mem.active_constraints.query is None
        assert mem.budget == 399
    assert (await token(http)) is not None
