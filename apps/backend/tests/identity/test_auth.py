import asyncio
import time
from datetime import UTC, datetime, timedelta
from io import StringIO
from secrets import token_urlsafe
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.security import decode, digest
from app.models.identity import AuthSession, User
from tests.mcp import TOOLS

pytestmark = pytest.mark.integration
EVAL = {"diet": "veg", "city": "Bengaluru", "budget": 500, "allergens": ["peanuts"]}
ME = "/api/auth/me"
PROFILE = "/api/profile"
ADDRESSES = "/api/addresses"
ISSUE = "/api/eval/token"
SIGNUP = "/api/auth/signup"
LOGIN = "/api/auth/login"
ROTATE = "/api/auth/refresh"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def account() -> dict[str, str]:
    return {
        "name": "Sam",
        "password": token_urlsafe(24),
        "city": "Pune",
        "email": f"Sam-{uuid4().hex}@example.org",
    }


async def register(client: AsyncClient) -> dict[str, str]:
    response = await client.post(SIGNUP, json=account())
    assert response.status_code == 201
    return bearer(response.json()["access_token"])


async def test_signup_login_logout_and_logs(
    client: AsyncClient, seeded_engine: AsyncEngine, log_stream: StringIO
) -> None:
    data = account()
    response = await client.post(SIGNUP, json=data)
    assert response.status_code == 201
    pair = response.json()
    assert set(pair) == {"access_token", "refresh_token", "expires_in", "token_type"}
    assert pair["token_type"] == "bearer" and pair["expires_in"] > 0
    assert response.headers["cache-control"] == "no-store"
    headers = bearer(pair["access_token"])
    identity = (await client.get(ME, headers=headers)).json()
    email = data["email"].lower()
    assert identity == {"id": identity["id"], "email": email, "name": "Sam", "is_evaluation": False}
    async with AsyncSession(seeded_engine) as db:
        row = (
            await db.execute(
                select(User.password_hash, AuthSession.refresh_digest)
                .join(AuthSession)
                .where(User.email == email)
            )
        ).one()
        assert row[0] and row[0].startswith("$argon2id$")
        assert row[1] == digest(pair["refresh_token"])
    assert (await client.post(SIGNUP, json={**data, "email": email})).status_code == 409
    bad = {"email": email, "password": "wrong"}
    for attempt in [bad, {**bad, "email": "missing@example.org"}]:
        error = await client.post(LOGIN, json=attempt)
        assert error.status_code == 401 and error.headers["www-authenticate"] == "Bearer"
    result = await client.post(LOGIN, json={"email": email, "password": data["password"]})
    assert result.status_code == 200
    second = bearer(result.json()["access_token"])
    assert (await client.get(ME, headers=second)).json() == identity
    assert (await client.post("/api/auth/logout", headers=headers)).status_code == 204
    assert (await client.get(ME, headers=headers)).status_code == 401
    assert (
        await client.post(ROTATE, json={"refresh_token": pair["refresh_token"]})
    ).status_code == 401
    assert (await client.get(ME, headers=second)).status_code == 200
    invalid = await client.post(LOGIN, json=data)
    assert invalid.status_code == 422
    for value in [email, data["password"], pair["access_token"], pair["refresh_token"]]:
        assert value.lower() not in (log_stream.getvalue() + invalid.text).lower()


@pytest.mark.parametrize("race", [False, True])
async def test_rotation_replay(client: AsyncClient, race: bool) -> None:
    pair = (await client.post(SIGNUP, json=account())).json()
    old = bearer(pair["access_token"])
    body = {"refresh_token": pair["refresh_token"]}

    async def rotate() -> Response:
        return await client.post(ROTATE, json=body)

    if race:
        responses = await asyncio.gather(rotate(), rotate())
        winner, loser = sorted(responses, key=lambda r: r.status_code)
    else:
        winner = await rotate()
        assert (await client.get(ME, headers=old)).status_code == 401
        assert (
            await client.get(ME, headers=bearer(winner.json()["access_token"]))
        ).status_code == 200
        loser = await rotate()
    assert (winner.status_code, loser.status_code) == (200, 401)
    new = winner.json()
    assert new["refresh_token"] != pair["refresh_token"]
    assert (await client.get(ME, headers=bearer(new["access_token"]))).status_code == 401
    replay = await client.post(ROTATE, json={"refresh_token": new["refresh_token"]})
    assert replay.status_code == 401


async def test_invalid_token_claims(client: AsyncClient, api: FastAPI) -> None:
    settings: Settings = api.state.settings
    pair = (await client.post(SIGNUP, json=account())).json()
    token = pair["access_token"]
    key = settings.jwt_secret.get_secret_value()
    payload = jwt.decode(token, key, algorithms=["HS256"], audience=settings.jwt_audience)
    tokens = [
        "malformed",
        token + ".more",
        token + "=",
        token + "!",
        pair["refresh_token"],
        jwt.encode(payload, token_urlsafe(32)),
        jwt.encode(payload, key, algorithm="HS384"),
    ]
    now = int(time.time())
    corruptions: list[dict[str, object]] = [
        {"exp": now - 1},
        {"iss": "foreign"},
        {"aud": "other"},
        {"sub": str(uuid4())},
        {"nbf": now + 200},
        {"iat": now + 100},
        {"sid": str(uuid4())},
        {"ver": 3},
    ]
    for changes in corruptions:
        tokens.append(jwt.encode({**payload, **changes}, key))
    for claim in ["exp", "sub", "aud", "iss", "use", "jti", "ver", "sid", "nbf", "iat"]:
        tokens.append(jwt.encode({k: v for k, v in payload.items() if k != claim}, key))
    for raw in tokens:
        result = await client.get(PROFILE, headers=bearer(raw))
        assert result.status_code == 401
        assert raw not in result.text
    assert (await client.get(ME)).status_code == 401
    assert (
        await client.get(ME, headers=[("Authorization", f"Bearer {token}")] * 2)
    ).status_code == 401
    for value in ["not-a-token", token]:
        assert (await client.post(ROTATE, json={"refresh_token": value})).status_code == 401


async def test_profile(client: AsyncClient) -> None:
    data = account()
    signup = await client.post(
        SIGNUP, json={**data, "delivery_address": "One Lane", "lat": 18, "lng": 73}
    )
    headers = bearer(signup.json()["access_token"])
    initial = (await client.get(PROFILE, headers=headers)).json()
    assert initial["delivery_address"] == "One Lane" and initial["diet"] == "veg"
    email = account()["email"].lower()
    changes = {
        "email": email,
        "current_password": data["password"],
        "city": "Mumbai",
        "name": "Dia",
        "budget": 0,
        "diet": "jain",
        "allergens": ["tree nuts", "eggs", "egg"],
        "delivery_address": "New Lane",
        "lat": "19.0589680",
        "lng": "72.8782220",
    }
    for patch, status in [
        ({"email": email}, 422),
        ({"email": email, "current_password": "wrong"}, 401),
        ({"budget": -1}, 422),
        ({"lat": 20}, 422),
        ({"lat": 100, "lng": 1}, 422),
        ({"user_id": str(uuid4())}, 422),
        ({"is_evaluation": True}, 422),
        ({"diet": "invalid"}, 422),
        ({"allergens": ["unknown"]}, 422),
        ({"name": "Changed", "city": "unknown"}, 422),
        ({}, 422),
    ]:
        assert (await client.patch(PROFILE, json=patch, headers=headers)).status_code == status
    assert (await client.get(PROFILE, headers=headers)).json() == initial
    response = await client.patch(PROFILE, headers=headers, json=changes)
    assert response.status_code == 200
    updated = response.json()
    assert "current_password" not in updated
    for field in ["name", "email", "diet", "budget", "city", "delivery_address", "lat", "lng"]:
        assert updated[field] == changes[field]
    assert updated["allergens"] == ["egg", "tree_nut"]
    assert (await client.get(PROFILE, headers=headers)).json() == updated
    clear = await client.patch(PROFILE, headers=headers, json={"city": "Delhi", "budget": None})
    assert clear.json()["delivery_address"] is None and clear.json()["budget"] is None
    assert (await client.get(ADDRESSES, headers=headers)).json()[0]["city"] == "Mumbai"
    login = await client.post(LOGIN, json={"email": email, "password": data["password"]})
    assert login.status_code == 200


async def test_addresses_and_ownership(client: AsyncClient) -> None:
    first = await register(client)
    second = await register(client)
    payload = {"city": "Pune", "address_line": "A", "lat": 18, "lng": 73}
    foreign = (await client.get(ME, headers=second)).json()["id"]
    for invalid in [{"user_id": foreign}, {"city": "Unknown"}, {"lat": None}, {"lng": 190}]:
        error = await client.post(ADDRESSES, json={**payload, **invalid}, headers=first)
        assert error.status_code == 422
    res = await client.post(ADDRESSES, json=payload, headers=first)
    assert res.status_code == 201 and res.json()["is_default"]
    path = ADDRESSES + "/" + res.json()["id"]
    assert (await client.get(ADDRESSES, headers=second)).json() == []
    for candidate in [path, ADDRESSES + "/" + str(uuid4())]:
        assert (await client.patch(candidate, headers=second, json=payload)).status_code == 404
        assert (await client.delete(candidate, headers=second)).status_code == 404
    change = await client.patch(path, headers=first, json={"address_line": "B"})
    assert change.json()["address_line"] == "B" and change.json()["lat"] is None
    await client.post(
        ADDRESSES, headers=first, json={"city": "Delhi", "address_line": "C", "is_default": True}
    )
    addresses = (await client.get(ADDRESSES, headers=first)).json()
    assert [a["is_default"] for a in addresses] == [True, False]
    assert (await client.get(PROFILE, headers=first)).json()["city"] == "Delhi"
    assert (await client.patch(path, headers=first, json={"is_default": True})).status_code == 200
    assert (await client.get(PROFILE, headers=first)).json()["city"] == "Pune"
    assert (await client.delete(path, headers=first)).status_code == 204
    assert (await client.get(PROFILE, headers=first)).json()["default_address_id"] is None
    assert (await client.delete(path, headers=first)).status_code == 404


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
async def test_fresh_evaluation_users(client: AsyncClient, diet: str) -> None:
    responses = await asyncio.gather(
        *(client.post(ISSUE, json={**EVAL, "diet": diet}) for _ in range(2))
    )
    profiles = []
    for response in responses:
        assert response.status_code == 200 and set(response.json()) == {"token"}
        token = response.json()["token"]
        headers = bearer(token)
        result = await client.get(PROFILE, headers=headers)
        assert result.status_code == 200
        profile = result.json()
        assert profile["email"] is None and profile["is_evaluation"] is True
        assert profile["city"] == "Bengaluru" and profile["diet"] == diet
        assert profile["allergens"] == ["peanut"] and profile["budget"] == 500
        assert (profile["lat"], profile["lng"]) == ("12.9680135", "77.5870950")
        addresses = (await client.get(ADDRESSES, headers=headers)).json()
        assert len(addresses) == 1 and addresses[0]["id"] == profile["default_address_id"]
        profiles.append(profile)
    assert profiles[0]["id"] != profiles[1]["id"]
    assert profiles[0]["default_address_id"] != profiles[1]["default_address_id"]
    assert (
        await client.delete(ADDRESSES + "/" + profiles[0]["default_address_id"], headers=headers)
    ).status_code == 404


async def test_evaluation_boundaries(client: AsyncClient) -> None:
    invalid_inputs: list[dict[str, object]] = [
        {"diet": "vegan"},
        {"allergens": ["invalid"]},
        {"budget": False},
        {"city": "missing"},
        {"budget": 1.2},
        {"budget": -1},
        {"email": "sam@example.org"},
        {"user_id": str(uuid4())},
    ]
    for change in invalid_inputs:
        assert (await client.post(ISSUE, json={**EVAL, **change})).status_code == 422
    token = (await client.post(ISSUE, json=EVAL)).json()["token"]
    headers = bearer(token)
    for patch in [
        {"diet": "nonveg"},
        {"allergens": []},
        {"budget": None},
        {"city": "Pune"},
        {"email": "sam@example.org", "current_password": "dummy"},
    ]:
        assert (await client.patch(PROFILE, json=patch, headers=headers)).status_code == 403
    other = {"city": "Mumbai", "address_line": "Outside"}
    assert (await client.post(ADDRESSES, json=other, headers=headers)).status_code == 403
    assert (await client.post(ROTATE, json={"refresh_token": token})).status_code == 401
    real = await register(client)
    address = (await client.get(PROFILE, headers=headers)).json()["default_address_id"]
    assert (await client.delete(ADDRESSES + "/" + address, headers=real)).status_code == 404


async def test_evaluation_token_streamable_http(api: FastAPI, client: AsyncClient) -> None:
    token = (await client.post(ISSUE, json=EVAL)).json()["token"]
    headers = bearer(token)
    async with api.router.lifespan_context(api):
        for invalid in [{}, bearer("malformed")]:
            response = await client.post("/mcp", headers=invalid, json={})
            assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
        origin = await client.post(
            "/mcp", headers={**headers, "Origin": "https://untrusted.invalid"}
        )
        assert origin.status_code == 403
        assert (await client.get("/mcp")).status_code == 401
        assert (await client.delete("/mcp")).status_code == 401
        client.headers.update(headers)
        async with streamable_http_client(
            str(client.base_url.join("/mcp")), http_client=client
        ) as (read, write, _):
            async with ClientSession(read, write) as protocol:
                init = await protocol.initialize()
                assert init.serverInfo.name == "Twiggy Genie"
                assert {tool.name for tool in (await protocol.list_tools()).tools} == TOOLS
        assert (await client.get(PROFILE)).status_code == 200
        assert (await client.post("/api/auth/logout")).status_code == 204
        assert (await client.post("/mcp", json={})).status_code == 401


@pytest.mark.parametrize(
    "endpoint",
    [
        ISSUE,
        LOGIN,
        ROTATE,
        SIGNUP,
        PROFILE,
        "/api/auth/verify-email/request",
        "/mcp",
        "/api/chat",
        "/api/chat/stream",
    ],
)
async def test_limits(api: FastAPI, endpoint: str, monkeypatch: pytest.MonkeyPatch) -> None:
    api.state.settings = api.state.settings.model_copy(
        update={
            "eval_limit_per_minute": 1,
            "auth_limit_per_minute": 1,
            "api_limit_per_minute": 1,
            "chat_limit_per_minute": 1,
        }
    )
    monkeypatch.setattr("app.core.limits.time", FixedTime)
    routes = [
        ISSUE,
        LOGIN,
        ROTATE,
        SIGNUP,
        PROFILE,
        "/api/auth/verify-email/request",
        "/mcp",
        "/api/chat",
        "/api/chat/stream",
    ]
    peer = ("192.0.2." + str(routes.index(endpoint) + 1), 123)
    async with AsyncClient(
        transport=ASGITransport(app=api, client=peer), base_url="http://127.0.0.1:8000"
    ) as caller:
        method = "GET" if endpoint == PROFILE else "POST"
        response = await caller.request(method, endpoint)
        assert response.status_code in (401, 422)
        response = await caller.request(
            method, endpoint, headers={"X-Forwarded-For": "203.0.113.9"}
        )
        assert response.status_code == 429 and response.headers["retry-after"] == "35"
        if endpoint == "/api/chat":
            assert (await caller.get("/api/cart")).status_code == 401
        assert (await caller.get("/health")).status_code == 200


class FixedTime:
    @staticmethod
    def time() -> int:
        return 60 * 30000000 + 25


@pytest.mark.parametrize(
    ("city", "lat", "lng"),
    [
        ("Bengaluru", "12.9680135", "77.5870950"),
        ("Chennai", "13.0689295", "80.2746715"),
        ("Delhi", "28.6224840", "77.2145660"),
        ("Hyderabad", "17.3892275", "78.4803605"),
        ("Mumbai", "19.0589680", "72.8782220"),
        ("Pune", "18.5115900", "73.8744730"),
    ],
)
async def test_city_location_optional_budget(
    client: AsyncClient, city: str, lat: str, lng: str
) -> None:
    data: dict[str, object] = {"diet": "jain", "allergens": [], "city": city}
    for budget in (None, 0):
        if budget is not None:
            data["budget"] = budget
        response = await client.post(ISSUE, json=data)
        assert response.status_code == 200
        headers = bearer(response.json()["token"])
        profile = (await client.get(PROFILE, headers=headers)).json()
        assert profile["budget"] == budget
        assert (profile["city"], profile["lat"], profile["lng"]) == (city, lat, lng)


async def test_invalid_registration_no_partial_account(client: AsyncClient) -> None:
    data = account()
    invalid: list[dict[str, object]] = [
        {"password": "short"},
        {"password": " " * 12},
        {"email": "invalid"},
        {"lat": 0, "lng": 0},
        {"is_evaluation": True},
        {"city": "unknown"},
    ]
    for changes in invalid:
        assert (await client.post(SIGNUP, json={**data, **changes})).status_code == 422
    assert (await client.post(SIGNUP, json=data)).status_code == 201


async def test_account_and_default_uniqueness_under_contention(client: AsyncClient) -> None:
    data = account()
    results = await asyncio.gather(*(client.post(SIGNUP, json=data) for _ in range(2)))
    created, duplicate = sorted(results, key=lambda res: res.status_code)
    assert (created.status_code, duplicate.status_code) == (201, 409)
    headers = bearer(created.json()["access_token"])
    responses = await asyncio.gather(
        *(
            client.post(
                ADDRESSES,
                headers=headers,
                json={"city": city, "address_line": "A", "is_default": True},
            )
            for city in ("Delhi", "Mumbai")
        )
    )
    assert all(response.status_code == 201 for response in responses)
    addresses = (await client.get(ADDRESSES, headers=headers)).json()
    assert len(addresses) == 2 and sum(a["is_default"] for a in addresses) == 1
    assert (await client.get(PROFILE, headers=headers)).json()["city"] == addresses[0]["city"]


async def test_server_session_expiry(
    api: FastAPI, client: AsyncClient, seeded_engine: AsyncEngine
) -> None:
    pair = (await client.post(SIGNUP, json=account())).json()
    claims = decode(api.state.settings, pair["access_token"], "access")
    async with seeded_engine.begin() as connection:
        past = datetime.now(UTC) - timedelta(hours=1)
        await connection.execute(
            update(AuthSession)
            .where(AuthSession.id == claims.sid)
            .values(created_at=past - timedelta(days=1), expires_at=past)
        )
    headers = bearer(pair["access_token"])
    assert (await client.get(ME, headers=headers)).status_code == 401
    assert (await client.post("/mcp", headers=headers)).status_code == 401
    assert (
        await client.post(ROTATE, json={"refresh_token": pair["refresh_token"]})
    ).status_code == 401


async def test_openapi_and_protected_routes(api: FastAPI, client: AsyncClient) -> None:
    paths = api.openapi()["paths"]
    assert not paths[ISSUE]["post"].get("security")
    for endpoint in [ME, PROFILE, ADDRESSES, ADDRESSES + "/{id}", "/api/auth/logout"]:
        for method, operation in paths[endpoint].items():
            assert operation["security"] == [{"HTTPBearer": []}]
            path = endpoint.replace("{id}", str(uuid4()))
            assert (await client.request(method, path)).status_code == 401


async def test_trusted_proxy_limits_unmatched_skip_and_email_change_revokes_other_sessions(
    api: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    orig = api.state.settings
    api.state.settings = orig.model_copy(
        update={
            "auth_limit_per_minute": 1,
            "api_limit_per_minute": 1,
            "trusted_proxy_cidrs": ("10.0.0.0/8",),
        }
    )
    monkeypatch.setattr("app.core.limits.time", FixedTime)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=api, client=("10.1.2.3", 443)),
            base_url="http://127.0.0.1:8000",
        ) as proxy_caller:
            first = await proxy_caller.post(
                LOGIN, headers={"X-Forwarded-For": "198.51.100.1, 10.9.9.9"}
            )
            assert first.status_code == 422
            # Same client IP via trusted proxy is throttled; a second client IP is isolated.
            blocked = await proxy_caller.post(
                LOGIN, headers={"X-Forwarded-For": "198.51.100.1, 10.9.9.9"}
            )
            assert blocked.status_code == 429
            other = await proxy_caller.post(
                LOGIN, headers={"X-Forwarded-For": "198.51.100.2, 10.9.9.9"}
            )
            assert other.status_code == 422
            # Unmatched /api/* routes return 404 without hitting RateWindow.
            assert (
                await proxy_caller.get(
                    "/api/does-not-exist-xyz", headers={"X-Forwarded-For": "198.51.100.1"}
                )
            ).status_code == 404
    finally:
        api.state.settings = orig

    # Changing email revokes other active sessions while preserving the caller's session.
    creds = account()
    s1 = (await client.post(SIGNUP, json=creds)).json()
    s2 = (
        await client.post(LOGIN, json={"email": creds["email"], "password": creds["password"]})
    ).json()
    new_email = f"changed-{uuid4().hex}@example.org"
    upd = await client.patch(
        PROFILE,
        headers=bearer(s1["access_token"]),
        json={"email": new_email, "current_password": creds["password"]},
    )
    assert upd.status_code == 200
    assert (await client.get(ME, headers=bearer(s1["access_token"]))).status_code == 200
    assert (await client.get(ME, headers=bearer(s2["access_token"]))).status_code == 401


async def test_active_session_cap_revokes_oldest_sessions(
    api: FastAPI, client: AsyncClient
) -> None:
    from app.services.auth import MAX_ACTIVE_SESSIONS

    orig = api.state.settings
    api.state.settings = orig.model_copy(update={"auth_limit_per_minute": 100})
    try:
        creds = account()
        tokens = [(await client.post(SIGNUP, json=creds)).json()["access_token"]]
        for _ in range(MAX_ACTIVE_SESSIONS):
            tokens.append(
                (
                    await client.post(
                        LOGIN, json={"email": creds["email"], "password": creds["password"]}
                    )
                ).json()["access_token"]
            )
        assert (await client.get(ME, headers=bearer(tokens[0]))).status_code == 401
        assert (await client.get(ME, headers=bearer(tokens[1]))).status_code == 200
        assert (await client.get(ME, headers=bearer(tokens[-1]))).status_code == 200
    finally:
        api.state.settings = orig
