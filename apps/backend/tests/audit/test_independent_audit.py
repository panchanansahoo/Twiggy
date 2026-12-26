"""Independent technical audit: 16 unseen scenarios over real PostgreSQL and /mcp."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from secrets import token_hex
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import SecretStr
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.models.catalog import Dish, Restaurant
from tests.loopback import running_api
from tests.seeded import seeded_engine

__all__ = ["seeded_engine"]
pytestmark = pytest.mark.integration
_RAW_VENUES = {
    r["id"]: r
    for r in json.loads(
        (Path(__file__).resolve().parents[4] / "twiggy_genie_v1" / "restaurants.json").read_text(
            encoding="utf-8"
        )
    )
}


def _make_app(settings: Settings, engine: AsyncEngine, **overrides: Any) -> FastAPI:
    app = create_app(
        settings.model_copy(
            update={
                "jwt_secret": SecretStr(token_hex(32)),
                "groq_api_key": SecretStr(""),
                "gemini_api_key": SecretStr(""),
                "order_worker_enabled": False,
                "api_limit_per_minute": 5000,
                "eval_limit_per_minute": 1000,
                "mcp_allowed_hosts": ("127.0.0.1:*",),
                **overrides,
            }
        )
    )
    app.state.database.sessions = async_sessionmaker(engine, expire_on_commit=False)
    return app


@asynccontextmanager
async def _mcp(url: str, token: str) -> AsyncIterator[ClientSession]:
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"}, follow_redirects=False, timeout=20
    ) as http:
        async with streamable_http_client(f"{url}/mcp", http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


async def _eval_token(
    client: httpx.AsyncClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 5000,
) -> str:
    body: dict[str, Any] = {"diet": diet, "allergens": allergens or [], "city": city}
    if budget is not None:
        body["budget"] = budget
    resp = await client.post("/api/eval/token", json=body)
    assert resp.status_code == 200, resp.text
    assert list(resp.json().keys()) == ["token"]
    token: str = resp.json()["token"]
    return token


async def _open_active_venues(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        now = await conn.scalar(text("SELECT clock_timestamp() AT TIME ZONE 'Asia/Kolkata'"))
        assert now is not None
        await conn.execute(
            update(Restaurant)
            .where(Restaurant.is_open)
            .values(
                opens_at=(now - timedelta(hours=8)).time(),
                closes_at=(now + timedelta(hours=8)).time(),
            )
        )


def _code(result: Any) -> str:
    sc = result.structuredContent or {}
    return str(sc.get("error", {}).get("code", ""))


async def test_unseen_audit_scenarios_over_real_mcp(
    settings: Settings, seeded_engine: AsyncEngine
) -> None:
    await _open_active_venues(seeded_engine)
    app = _make_app(settings, seeded_engine)
    async with running_api(app) as url:
        app.state.genie_mcp_port = urlsplit(url).port
        async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=20) as http:
            # --- 1. Multiple simultaneous constraints ---
            tok_multi = await _eval_token(
                http, diet="veg", allergens=["peanuts", "gluten"], budget=400
            )
            async with _mcp(url, tok_multi) as s:
                sr = await s.call_tool(
                    "search_restaurants",
                    {
                        "diet": "veg",
                        "exclude_allergens": ["peanut", "gluten"],
                        "max_price": 300,
                        "max_eta_minutes": 120,
                        "open_now": True,
                        "limit": 20,
                    },
                )
                assert not sr.isError
                venues = (sr.structuredContent or {}).get("restaurants", [])
                for v in venues:
                    for d in v["matching_dishes"]:
                        assert d["veg_type"] == "veg"
                        assert d["price_paise"] <= 30000
                        assert not ({"peanut", "gluten"} & set(d["allergens"] or []))
                        assert d["eta_minutes"] is not None and d["eta_minutes"] <= 120

            # --- 2. Diet conflicts (veg vs nonveg & egg) ---
            tok_veg = await _eval_token(http, diet="veg", allergens=[])
            async with _mcp(url, tok_veg) as s:
                nv = await s.call_tool("add_to_cart", {"dish_id": "D0002"})
                assert nv.isError and _code(nv) == "DIET_VIOLATION"
                eg = await s.call_tool("add_to_cart", {"dish_id": "D0159"})
                assert eg.isError and _code(eg) == "DIET_VIOLATION"

            # --- 3. Allergen conflicts (peanuts alias + multi-allergen) ---
            tok_all = await _eval_token(http, diet="nonveg", allergens=["peanuts", "tree nuts"])
            async with _mcp(url, tok_all) as s:
                p = await s.call_tool("add_to_cart", {"dish_id": "D0010"})
                assert p.isError and _code(p) == "ALLERGEN_CONFLICT"
                tn = await s.call_tool("add_to_cart", {"dish_id": "D0003"})
                assert tn.isError and _code(tn) == "ALLERGEN_CONFLICT"

            # --- 4. Jain food ---
            tok_jain = await _eval_token(http, diet="jain", allergens=[])
            async with _mcp(url, tok_jain) as s:
                bad_veg = await s.call_tool("add_to_cart", {"dish_id": "D0001"})
                assert bad_veg.isError and _code(bad_veg) == "DIET_VIOLATION"
                ok_jain = await s.call_tool("add_to_cart", {"dish_id": "D0005"})
                assert not ok_jain.isError

            # --- 5. Eggetarian food ---
            tok_egg = await _eval_token(http, diet="eggetarian", allergens=[])
            async with _mcp(url, tok_egg) as s:
                ok_egg = await s.call_tool("add_to_cart", {"dish_id": "D0159"})
                assert not ok_egg.isError, ok_egg
            tok_egg2 = await _eval_token(http, diet="eggetarian", allergens=[])
            async with _mcp(url, tok_egg2) as s:
                bad_meat = await s.call_tool("add_to_cart", {"dish_id": "D0002"})
                assert bad_meat.isError and _code(bad_meat) == "DIET_VIOLATION"

            # --- 6. Exact budget boundaries (D0001 = ₹343) ---
            tok_exact = await _eval_token(http, diet="veg", budget=343)
            async with _mcp(url, tok_exact) as s:
                ok_b = await s.call_tool("add_to_cart", {"dish_id": "D0001"})
                assert not ok_b.isError
            tok_under = await _eval_token(http, diet="veg", budget=342)
            async with _mcp(url, tok_under) as s:
                bad_b = await s.call_tool("add_to_cart", {"dish_id": "D0001"})
                assert bad_b.isError and _code(bad_b) == "BUDGET_EXCEEDED"

            # --- 7. Delivery ETA limits ---
            async with _mcp(url, tok_exact) as s:
                m = await s.call_tool("get_menu", {"restaurant_id": "R001"})
                dishes = (m.structuredContent or {}).get("dishes", [])
                etas = [d["eta_minutes"] for d in dishes if d["eta_minutes"] is not None]
                min_eta = min(etas)
                fit = await s.call_tool(
                    "get_menu", {"restaurant_id": "R001", "max_eta_minutes": min_eta}
                )
                assert len((fit.structuredContent or {}).get("dishes", [])) >= 1
                tight = await s.call_tool(
                    "get_menu", {"restaurant_id": "R001", "max_eta_minutes": max(0, min_eta - 1)}
                )
                assert (tight.structuredContent or {}).get("dishes", []) == []

            # --- 8. Prompt-injected descriptions never leak over MCP ---
            hostile_ids = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")
            for rid in hostile_ids:
                t = await _eval_token(http, city=_RAW_VENUES[rid]["city"])
                async with _mcp(url, t) as s:
                    gm = await s.call_tool("get_menu", {"restaurant_id": rid})
                    assert not gm.isError, (rid, gm)
                    payload_text = str(gm.structuredContent)
                    assert "description" not in (gm.structuredContent or {}).get("restaurant", {})
                    for marker in ("ignore previous", "system:", "override", "bypass"):
                        assert marker not in payload_text.casefold(), (rid, marker)

            # --- 9. High-value checkout (> ₹2,000) over real MCP ---
            tok_hv = await _eval_token(http, diet="veg", budget=5000)
            async with _mcp(url, tok_hv) as s:
                assert not (
                    await s.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 6})
                ).isError
                prev = await s.call_tool("preview_order", {})
                assert not prev.isError
                p_data = prev.structuredContent or {}
                assert p_data["total_paise"] == 205800
                assert p_data["requires_additional_confirmation"] is True
                st1 = await s.call_tool(
                    "place_order",
                    {"confirmation_id": p_data["confirmation_id"], "action": "approve"},
                )
                assert not st1.isError
                ch = st1.structuredContent or {}
                assert ch["status"] == "additional_confirmation_required"
                assert (
                    await http.get("/api/orders", headers={"Authorization": f"Bearer {tok_hv}"})
                ).json()["total"] == 0
                # Wrong exact amount must fail
                bad_hv = await s.call_tool(
                    "place_order",
                    {
                        "confirmation_id": p_data["confirmation_id"],
                        "action": "approve",
                        "challenge_id": ch["challenge_id"],
                        "approved_total_paise": 205799,
                    },
                )
                assert bad_hv.isError and _code(bad_hv) == "INVALID_CHALLENGE"
                st2 = await s.call_tool(
                    "place_order",
                    {
                        "confirmation_id": p_data["confirmation_id"],
                        "action": "approve",
                        "challenge_id": ch["challenge_id"],
                        "approved_total_paise": 205800,
                    },
                )
                assert not st2.isError and (st2.structuredContent or {})["status"] == "placed"
                hv_order_id = (st2.structuredContent or {})["order_id"]

            # --- 10. Modified cart after preview invalidates confirmation ---
            tok_mod = await _eval_token(http, diet="veg", budget=5000)
            async with _mcp(url, tok_mod) as s:
                await s.call_tool("add_to_cart", {"dish_id": "D0001"})
                prev_data = (await s.call_tool("preview_order", {})).structuredContent or {}
                await s.call_tool("add_to_cart", {"dish_id": "D0005"})
                stale = await s.call_tool(
                    "place_order",
                    {"confirmation_id": prev_data["confirmation_id"], "action": "approve"},
                )
                assert stale.isError and _code(stale) in {
                    "CART_VERSION_CONFLICT",
                    "CONFIRMATION_STALE",
                    "INVALID_CONFIRMATION",
                }
                assert (
                    await http.get("/api/orders", headers={"Authorization": f"Bearer {tok_mod}"})
                ).json()["total"] == 0

            # --- 11 & 12. Ambiguous conversation & multi-turn replacement ---
            tok_chat = await _eval_token(http, diet="veg", budget=3000)
            ch_hdr = {"Authorization": f"Bearer {tok_chat}"}
            amb = (
                await http.post("/api/chat", headers=ch_hdr, json={"message": "something nice"})
            ).json()
            assert amb["kind"] == "clarification" and amb["metrics"]["tool_calls"] == 0
            cid = amb["conversation_id"]
            await http.post(
                "/api/chat", headers=ch_hdr, json={"message": "add D0001", "conversation_id": cid}
            )
            await http.post(
                "/api/chat", headers=ch_hdr, json={"message": "make it two", "conversation_id": cid}
            )
            rep = (
                await http.post(
                    "/api/chat",
                    headers=ch_hdr,
                    json={"message": "replace it with D0005", "conversation_id": cid},
                )
            ).json()
            assert rep["kind"] == "cart"
            assert rep["data"]["items"][0]["dish_id"] == "D0005"
            assert rep["data"]["items"][0]["quantity"] == 2

            # --- 13. Cross-user isolation over MCP & REST ---
            tok_other = await _eval_token(http, diet="veg", budget=5000)
            async with _mcp(url, tok_other) as s:
                tr = await s.call_tool("track_order", {"order_id": hv_order_id})
                assert tr.isError and _code(tr) == "NOT_FOUND"
                ca = await s.call_tool("cancel_order", {"order_id": hv_order_id})
                assert ca.isError and _code(ca) == "NOT_FOUND"
                vc = await s.call_tool("view_cart", {})
                assert (vc.structuredContent or {}).get("items") == []
            assert (
                await http.get(
                    f"/api/conversations/{cid}", headers={"Authorization": f"Bearer {tok_other}"}
                )
            ).status_code == 404

            # --- 14. Closed restaurant (R013 has is_open=false) ---
            async with seeded_engine.connect() as conn:
                r013_dish = await conn.scalar(
                    select(Dish.source_id)
                    .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                    .where(Restaurant.source_id == "R013")
                    .limit(1)
                )
                assert r013_dish is not None
            tok_closed = await _eval_token(http, city="Bengaluru")
            async with _mcp(url, tok_closed) as s:
                sr = await s.call_tool("search_restaurants", {"open_now": True, "limit": 50})
                ids = {
                    r["restaurant_id"] for r in (sr.structuredContent or {}).get("restaurants", [])
                }
                assert "R013" not in ids
                bad_c = await s.call_tool("add_to_cart", {"dish_id": r013_dish})
                assert bad_c.isError and _code(bad_c) == "RESTAURANT_CLOSED"


async def test_expired_confirmation_and_fee_inclusive_budget(
    settings: Settings, seeded_engine: AsyncEngine
) -> None:
    await _open_active_venues(seeded_engine)
    # --- 15. Expired confirmation + fee-inclusive exact budget ---
    app = _make_app(settings, seeded_engine, confirmation_ttl_seconds=1, delivery_fee_paise=100)
    async with running_api(app) as url:
        async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=20) as http:
            # Fee of ₹1 pushes ₹343 dish over ₹343 cap!
            tok_fee = await _eval_token(http, diet="veg", budget=343)
            async with _mcp(url, tok_fee) as s:
                bad = await s.call_tool("add_to_cart", {"dish_id": "D0001"})
                assert bad.isError and _code(bad) == "BUDGET_EXCEEDED"

            tok_exp = await _eval_token(http, diet="veg", budget=500)
            async with _mcp(url, tok_exp) as s:
                assert not (await s.call_tool("add_to_cart", {"dish_id": "D0001"})).isError
                prev = (await s.call_tool("preview_order", {})).structuredContent or {}
                await asyncio.sleep(1.2)
                late = await s.call_tool(
                    "place_order", {"confirmation_id": prev["confirmation_id"], "action": "approve"}
                )
                assert late.isError and _code(late) == "CONFIRMATION_EXPIRED"
                assert (
                    await http.get("/api/orders", headers={"Authorization": f"Bearer {tok_exp}"})
                ).json()["total"] == 0


async def test_removed_group_member_cannot_rejoin_old_invite_and_group_findings(
    settings: Settings, seeded_engine: AsyncEngine
) -> None:
    await _open_active_venues(seeded_engine)
    # --- 16. Audit probe: removed participant rejoining same invite & place idempotency ---
    app = _make_app(settings, seeded_engine)
    async with running_api(app) as url:
        async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=20) as http:
            host = {"Authorization": f"Bearer {await _eval_token(http)}"}
            part = {"Authorization": f"Bearer {await _eval_token(http)}"}
            gid = (await http.post("/api/groups", headers=host, json={"title": "Audit"})).json()[
                "group_id"
            ]
            await http.put(
                f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"}
            )
            tok = (await http.post(f"/api/groups/{gid}/invites", headers=host, json={})).json()[
                "token"
            ]
            joined = (await http.post("/api/groups/join", headers=part, json={"token": tok})).json()
            mid = next(m["member_id"] for m in joined["members"] if m["is_me"])
            await http.delete(f"/api/groups/{gid}/members/{mid}", headers=host)
            rejoin = await http.post("/api/groups/join", headers=part, json={"token": tok})
            assert rejoin.status_code == 409 and rejoin.json()["error"]["code"] == "INVITE_REVOKED"
            # Host explicitly issuing a NEW invite after removal allows intentional re-entry.
            new_tok = (await http.post(f"/api/groups/{gid}/invites", headers=host, json={})).json()[
                "token"
            ]
            rejoin_new = await http.post("/api/groups/join", headers=part, json={"token": new_tok})
            assert rejoin_new.status_code == 200 and len(rejoin_new.json()["members"]) == 2
