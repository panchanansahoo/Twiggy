"""Tests for opt-in MCP URL-mode elicitation (-32042) and non-eval > ₹2,000 password step-up."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from secrets import token_hex
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from mcp import ClientSession, McpError, types
from mcp.client.streamable_http import streamable_http_client
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.mcp_server.elicitation import checkout_url_elicitation, url_elicitation_required_error
from tests.loopback import running_api
from tests.schedule import open_schedule
from tests.seeded import seeded_engine

pytestmark = pytest.mark.integration

__all__ = ["seeded_engine", "open_schedule"]


def test_url_elicitation_payload_shape() -> None:
    params = checkout_url_elicitation("https://app.example.org/checkout", message="Approve order")
    assert params.mode == "url"
    assert params.url == "https://app.example.org/checkout"
    assert UUID(params.elicitationId)
    err = url_elicitation_required_error(
        "https://app.example.org/checkout", message="Approve order"
    )
    assert err.error.code == types.URL_ELICITATION_REQUIRED == -32042
    assert isinstance(err.error.data, dict)
    elicitations = err.error.data["elicitations"]
    assert len(elicitations) == 1
    assert elicitations[0]["mode"] == "url"
    assert elicitations[0]["url"] == "https://app.example.org/checkout"
    assert UUID(elicitations[0]["elicitationId"])


def _make_api(engine: AsyncEngine, **overrides: object) -> FastAPI:
    url = engine.url
    settings = Settings(
        _env_file=None,
        app_env="test",
        order_worker_enabled=False,
        postgres_host=url.host or "127.0.0.1",
        postgres_port=url.port or 5432,
        postgres_db=url.database or "twiggy",
        postgres_user=url.username or "twiggy",
        postgres_password=SecretStr(url.password or "test-only"),
        jwt_secret=SecretStr(token_hex(32)),
        cors_origins=("http://localhost:3000",),
        mcp_allowed_hosts=("127.0.0.1:*",),
        readiness_timeout_seconds=1.0,
        **overrides,  # type: ignore[arg-type]
    )
    api = create_app(settings)
    api.state.database.engine = engine
    api.state.database.sessions = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    return api


@asynccontextmanager
async def _mcp_session(url: str, bearer: str) -> AsyncIterator[ClientSession]:
    headers = {"Authorization": bearer, "Origin": "http://localhost:3000"}
    async with httpx.AsyncClient(headers=headers, trust_env=False, follow_redirects=False) as http:
        async with streamable_http_client(url + "/mcp", http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


async def test_mcp_require_url_elicitation_blocks_approve_allows_decline(
    seeded_engine: AsyncEngine, open_schedule: object
) -> None:
    api = _make_api(seeded_engine, mcp_require_url_elicitation=True)
    try:
        async with running_api(api) as url:
            async with httpx.AsyncClient(base_url=url, trust_env=False) as http:
                tok = await http.post(
                    "/api/eval/token",
                    json={"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 3000},
                )
                assert tok.status_code == 200
                bearer = "Bearer " + str(tok.json()["token"])
            async with _mcp_session(url, bearer) as session:
                tools = {t.name: t for t in (await session.list_tools()).tools}
                assert "current_password" not in tools["place_order"].inputSchema["properties"]
                await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                preview = await session.call_tool("preview_order", {})
                assert not preview.isError and preview.structuredContent is not None
                cid = preview.structuredContent["confirmation_id"]

                for bad_args in (
                    {"confirmation_id": cid},
                    {"confirmation_id": cid, "action": "approve"},
                    {"confirmation_id": cid, "action": "Approve"},
                    {"confirmation_id": cid, "action": None},
                ):
                    with pytest.raises(McpError) as exc_info:
                        await session.call_tool("place_order", bad_args)
                    assert exc_info.value.error.code == types.URL_ELICITATION_REQUIRED
                    data = exc_info.value.error.data
                    assert isinstance(data, dict)
                    el = data["elicitations"][0]
                    assert el["mode"] == "url"
                    assert el["url"] == "http://localhost:3000/checkout"
                    assert cid not in str(data)

                async with httpx.AsyncClient(
                    base_url=url, headers={"Authorization": bearer}, trust_env=False
                ) as http:
                    assert (await http.get("/api/orders")).json()["total"] == 0

                declined = await session.call_tool(
                    "place_order", {"confirmation_id": cid, "action": "decline"}
                )
                assert not declined.isError
                assert declined.structuredContent == {"status": "declined"}
    finally:
        await api.state.database.close()


async def test_high_value_password_step_up_for_non_eval_only(
    seeded_engine: AsyncEngine, open_schedule: object
) -> None:
    api = _make_api(seeded_engine, high_value_password_step_up=True)
    password = "Strong-StepUp-Password-123!"
    try:
        async with running_api(api) as url:
            async with httpx.AsyncClient(base_url=url, trust_env=False) as http:
                signup = await http.post(
                    "/api/auth/signup",
                    json={
                        "name": "Step Up User",
                        "email": "stepup@example.org",
                        "password": password,
                        "city": "Bengaluru",
                        "diet": "veg",
                        "allergens": [],
                        "delivery_address": "10 MG Road",
                        "lat": 12.9716,
                        "lng": 77.5946,
                    },
                )
                assert signup.status_code == 201, signup.text
                user_bearer = "Bearer " + str(signup.json()["access_token"])
                uh = {"Authorization": user_bearer}
                add = await http.post(
                    "/api/cart/items",
                    headers=uh,
                    json={"dish_id": "D0001", "quantity": 6},
                )
                assert add.status_code == 200, add.text
                total_paise = int(add.json()["total_paise"])
                assert total_paise > 200_000

                review = await http.post("/api/orders/preview", headers=uh, json={})
                assert review.status_code == 200
                cid = review.json()["confirmation_id"]
                stage1 = await http.post(
                    "/api/orders/place",
                    headers=uh,
                    json={"confirmation_id": cid, "action": "approve"},
                )
                assert stage1.status_code == 200
                assert stage1.json()["status"] == "additional_confirmation_required"
                assert stage1.json()["requires_password_step_up"] is True
                challenge_id = stage1.json()["challenge_id"]

                # Missing or wrong password must return 403 and create no order.
                for extra in ({}, {"current_password": "wrong-password-123!"}):
                    denied = await http.post(
                        "/api/orders/place",
                        headers=uh,
                        json={
                            "confirmation_id": cid,
                            "challenge_id": challenge_id,
                            "approved_total_paise": total_paise,
                            **extra,
                        },
                    )
                    assert denied.status_code == 403
                    assert denied.json()["error"]["code"] == "INVALID_APPROVAL"
                assert (await http.get("/api/orders", headers=uh)).json()["total"] == 0

                # MCP place_order rejects current_password entirely.
                async with _mcp_session(url, user_bearer) as session:
                    mcp_bad = await session.call_tool(
                        "place_order",
                        {
                            "confirmation_id": cid,
                            "challenge_id": challenge_id,
                            "approved_total_paise": total_paise,
                            "current_password": password,
                        },
                    )
                    assert mcp_bad.isError and mcp_bad.structuredContent is not None
                    assert mcp_bad.structuredContent["error"]["code"] == "VALIDATION_ERROR"

                # Correct password completes stage 2 over REST; retry ledger stays password-free.
                ok = await http.post(
                    "/api/orders/place",
                    headers={**uh, "Idempotency-Key": "stepup-final"},
                    json={
                        "confirmation_id": cid,
                        "challenge_id": challenge_id,
                        "approved_total_paise": total_paise,
                        "current_password": password,
                    },
                )
                assert ok.status_code == 200, ok.text
                assert ok.json()["status"] == "placed"
                async with api.state.database.autocommit_sessions() as db:
                    raw = (
                        await db.execute(text("SELECT request_digest FROM checkout_requests"))
                    ).all()
                    assert password not in str(raw)

                # Evaluation accounts have no password and keep their two-stage flow unchanged.
                eval_tok = await http.post(
                    "/api/eval/token",
                    json={"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 3000},
                )
                eh = {"Authorization": "Bearer " + str(eval_tok.json()["token"])}
                e_add = await http.post(
                    "/api/cart/items", headers=eh, json={"dish_id": "D0001", "quantity": 6}
                )
                e_rev = await http.post("/api/orders/preview", headers=eh, json={})
                e_cid = e_rev.json()["confirmation_id"]
                e_s1 = await http.post(
                    "/api/orders/place", headers=eh, json={"confirmation_id": e_cid}
                )
                assert e_s1.json()["status"] == "additional_confirmation_required"
                assert e_s1.json()["requires_password_step_up"] is False
                e_s2 = await http.post(
                    "/api/orders/place",
                    headers=eh,
                    json={
                        "confirmation_id": e_cid,
                        "challenge_id": e_s1.json()["challenge_id"],
                        "approved_total_paise": e_add.json()["total_paise"],
                    },
                )
                assert e_s2.status_code == 200 and e_s2.json()["status"] == "placed"
    finally:
        await api.state.database.close()


async def test_password_step_up_enforces_strict_auth_rate_limit(
    seeded_engine: AsyncEngine, open_schedule: object
) -> None:
    api = _make_api(seeded_engine, high_value_password_step_up=True, auth_limit_per_minute=2)
    try:
        async with running_api(api) as url:
            async with httpx.AsyncClient(base_url=url, trust_env=False) as http:
                signup = await http.post(
                    "/api/auth/signup",
                    json={
                        "name": "Rate Limited User",
                        "email": "ratelimit-stepup@example.org",
                        "password": "Strong-StepUp-Password-123!",
                        "city": "Bengaluru",
                        "diet": "veg",
                        "allergens": [],
                        "delivery_address": "10 MG Road",
                        "lat": 12.9716,
                        "lng": 77.5946,
                    },
                )
                assert signup.status_code == 201, signup.text
                uh = {"Authorization": "Bearer " + str(signup.json()["access_token"])}
                body = {"confirmation_id": "not-issued", "current_password": "wrong-password-123!"}
                assert (
                    await http.post("/api/orders/place", headers=uh, json=body)
                ).status_code == 409
                assert (
                    await http.post("/api/orders/place", headers=uh, json=body)
                ).status_code == 409
                limited = await http.post("/api/orders/place", headers=uh, json=body)
                assert limited.status_code == 429
                assert limited.json()["error"]["code"] == "RATE_LIMITED"
                assert int(limited.headers["retry-after"]) >= 1
    finally:
        await api.state.database.close()
