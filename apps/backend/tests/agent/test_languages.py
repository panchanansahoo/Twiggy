"""The normal HTTP, LangGraph and MCP path with a deterministic model."""

from typing import Any

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.agent.test_chat import Chat, http, token
from tests.schedule import open_active_venues

__all__ = ["http"]
pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(scope="module", loop_scope="module", autouse=True)
async def language_menu(seeded_engine: AsyncEngine) -> None:
    # These translation cases need dishes from multiple venues. The shared
    # R001 fixture alone has no spice-4 veg item within the ₹300 example.
    await open_active_venues(seeded_engine)


@pytest.mark.parametrize(
    ("message", "language", "label"),
    [
        ("Mujhe ₹300 ke andar spicy veg food chahiye.", "hinglish", "Mirch"),
        ("मुझे ३०० रुपये के अंदर तीखा शाकाहारी खाना चाहिए।", "hi", "तीखापन"),
        ("আমাকে ৩০০ টাকার মধ্যে ঝাল নিরামিষ খাবার দেখাও।", "bn", "ঝাল"),
        ("Mujhe teen sau rupaye ke andar spicy veg food chahiye", "hinglish", "Mirch"),
    ],
)
async def test_search(http: AsyncClient, message: str, language: str, label: str) -> None:
    c = Chat(http, await token(http))
    r = await c.ask(message)
    assert r["kind"] == "options", r
    assert r["language"] == language and label in r["message"]
    assert all(
        d["price_paise"] <= 30000 and d["spice_level"] == 4 and d["veg_type"] == "veg"
        for d in r["data"]["dishes"]
    )


@pytest.mark.parametrize(
    "message",
    [
        "Peanut bilkul nahi hona chahiye.",
        "मूंगफली बिल्कुल नहीं चाहिए।",
        "मुझे मूंगफली से एलर्जी है।",
        "চিনাবাদাম ছাড়া খাবার দেখাও।",
    ],
)
async def test_negation(http: AsyncClient, message: str) -> None:
    c = Chat(http, await token(http))
    await c.ask(message)
    blocked = await c.ask("add D0010")
    assert "ALLERGEN_CONFLICT" in blocked["errors"]
    assert not (await http.get("/api/cart", headers=c.headers)).json()["items"]


async def test_edits(http: AsyncClient) -> None:
    c = Chat(http, await token(http))
    assert (await c.ask("D0001 जोड़ो"))["kind"] == "cart"
    assert (await c.ask("Isko do kar do."))["data"]["items"][0]["quantity"] == 2
    for text in [
        "Paneer hata ke kuch aur add karo.",
        "isko add mat karo",
        "इसे मत हटाओ",
        "दो या तीन कर दो",
    ]:
        r = await c.ask(text)
        assert r["kind"] == "clarification" and not r["metrics"]["tool_calls"]
    assert (await c.ask("कार्ट दिखाओ"))["data"]["items"][0]["quantity"] == 2
    assert (await c.ask("অর্ডার দেখাও"))["language"] == "bn"


async def test_followups(http: AsyncClient) -> None:
    c = Chat(http, await token(http))
    await c.ask("Mujhe spicy veg food chahiye")
    mild = await c.ask("Thoda kam spicy dikhao.")
    assert mild["kind"] == "options" and all(d["spice_level"] < 4 for d in mild["data"]["dishes"])
    timed = await c.ask("30 minute ke andar delivery chahiye.")
    assert timed["kind"] == "options" and all(
        d["eta_minutes"] <= 30 for d in timed["data"]["dishes"]
    )
    assert (await c.ask("Order ka status kya hai?"))["intent"] == "track"


@pytest.mark.parametrize(
    "message",
    [
        "Mujhe ₹300 ya ₹500 ke andar food chahiye",
        "मेरा बजट तीन या पाँच सौ रुपये है",
        "Mujhe ₹3,0 ke andar veg chahiye",
    ],
)
async def test_ambiguous_limit(http: AsyncClient, message: str) -> None:
    c = Chat(http, await token(http))
    r = await c.ask(message)
    assert r["kind"] == "clarification" and r["metrics"]["tool_calls"] == 0
    assert (await c.ask("add D0001"))["kind"] == "clarification"
    await c.ask("300")
    assert "BUDGET_EXCEEDED" in (await c.ask("add D0001"))["errors"]


async def test_spoken_approval(http: AsyncClient) -> None:
    c = Chat(http, await token(http))

    async def voice(message: str, review: dict[str, Any] | None) -> None:
        response = await http.post(
            "/api/chat",
            headers=c.headers,
            json={
                "message": message,
                "conversation_id": c.cid,
                "reply_to": review["message_id"] if review else None,
                "input_mode": "voice",
                "language": "hi",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["kind"] == "clarification" and body["metrics"]["tool_calls"] == 0
        assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 0

    await c.ask("add 6 D0001")
    review = await c.ask("ऑर्डर कर दो")
    assert review["kind"] == "preview" and "₹2,058" in review["message"]
    await voice("हाँ", review)
    review = await c.ask("checkout")
    await voice("yes, please", None)
    review = await c.ask("checkout")
    second = await c.ask("हाँ", review["message_id"])
    assert second["kind"] == "second_approval"
    await voice("yes", second)
    review = await c.ask("checkout")
    second = await c.ask("हाँ", review["message_id"])
    await voice("জি হ্যাঁ", None)
    review = await c.ask("checkout")
    second = await c.ask("haan", review["message_id"])
    assert (await c.ask("হ্যাঁ", second["message_id"]))["kind"] == "placed"
    assert (await c.ask("Order ka status kya hai?"))["data"]["status"] == "PLACED"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("₹२,००० के अंदर खाना दिखाओ", 2000),
        ("Mujhe 300 rupaye se kam veg dikhao", 299),
        ("দুই হাজার টাকার মধ্যে খাবার দেখাও", 2000),
        ("Mujhe ₹300.50 ke andar food chahiye", 300),
        ("तीन सौ पचास रुपये तक खाना दिखाओ", 350),
    ],
)
def test_local_amounts(text: str, expected: int) -> None:
    from app.agent.constraints import extract
    from app.agent.language import parse

    req = parse(text)
    assert not req.problem and min(extract(req.text).caps) == expected


async def test_diet_and_compound_allergy(http: AsyncClient) -> None:
    c = Chat(http, await token(http))
    await c.ask("Peanut aur gluten bilkul nahi chahiye")
    assert "ALLERGEN_CONFLICT" in (await c.ask("add D0010"))["errors"]
    assert "ALLERGEN_CONFLICT" in (await c.ask("add D0004"))["errors"]
    await c.ask("मुझे जैन खाना चाहिए")
    assert "DIET_VIOLATION" in (await c.ask("add D0001"))["errors"]


async def test_negated_writes_and_decline(http: AsyncClient) -> None:
    c = Chat(http, await token(http))
    await c.ask("add D0001")
    review = await c.ask("ऑर्डर कर दो")
    assert (await c.ask("नहीं", review["message_id"]))["kind"] == "declined"
    for msg in ("D0005 add na karo", "অর্ডার করো না", "don't add D0005"):
        assert (await c.ask(msg))["kind"] == "clarification"
    assert (await http.get("/api/orders", headers=c.headers)).json()["total"] == 0
    assert len((await http.get("/api/cart", headers=c.headers)).json()["items"]) == 1
