import asyncio
import json
from io import StringIO
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import get_session
from app.main import create_app


async def test_health_is_independent(api: FastAPI, client: AsyncClient) -> None:
    def no_database() -> None:
        raise AssertionError("Liveness cannot depend on a database")

    api.dependency_overrides[get_session] = no_database
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"
    assert UUID(response.headers["x-request-id"]).version == 4


@pytest.mark.parametrize("outcome", ["ok", "unavailable", "timeout", "wrong_result"])
async def test_readiness(
    api: FastAPI,
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    outcome: str,
    log_stream: StringIO,
) -> None:
    queries = []

    async def scalar(self: AsyncSession, query: object) -> int:
        queries.append(str(query))
        if outcome == "timeout":
            await asyncio.sleep(1)
        if outcome == "unavailable":
            raise OSError("private connection details")
        return 0 if outcome == "wrong_result" else 1

    monkeypatch.setattr(AsyncSession, "scalar", scalar)
    response = await client.get("/ready")
    assert queries == ["SELECT 1"]
    assert response.headers["cache-control"] == "no-store"
    if outcome == "ok":
        assert response.status_code == 200
        assert response.json() == {"status": "ready", "database": "ok"}
    else:
        assert response.status_code == 503
        assert response.json() == {"status": "not_ready", "database": "unavailable"}
        assert "private connection details" not in log_stream.getvalue()
        assert (await client.get("/health")).status_code == 200


@pytest.mark.integration
async def test_real_postgres() -> None:
    app = create_app(Settings())
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/ready")
            assert response.status_code == 200
            assert response.json() == {"status": "ready", "database": "ok"}


async def test_request_ids_and_logs(client: AsyncClient, log_stream: StringIO) -> None:
    identifiers = ["one", "two", "invalid id", "x" * 65]
    responses = await asyncio.gather(
        *(
            client.get(
                "/health?secret=sensitive",
                headers={"X-Request-ID": i, "Authorization": "sensitive"},
            )
            for i in identifiers
        )
    )
    returned = [r.headers["x-request-id"] for r in responses]
    assert returned[:2] == identifiers[:2]
    assert all(UUID(i).version == 4 for i in returned[2:])
    assert len(set(returned)) == 4
    output = log_stream.getvalue()
    assert "sensitive" not in output
    entries = [json.loads(line) for line in output.splitlines()]
    assert {e["request_id"] for e in entries} == set(returned)
    assert all(e["event"] == "request.completed" and e["status"] == 200 for e in entries)


@pytest.mark.parametrize(
    ("origin", "method", "allowed"),
    [
        ("http://localhost:3000", "GET", True),
        ("http://localhost:3000", "POST", True),
        ("http://localhost:3000", "PUT", True),
        ("http://localhost:3000", "HEAD", False),
        ("http://localhost:3000.example.org", "GET", False),
    ],
)
async def test_cors(client: AsyncClient, origin: str, method: str, allowed: bool) -> None:
    res = await client.options(
        "/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "X-Request-ID",
        },
    )
    assert res.status_code == (200 if allowed else 400)
    assert res.headers["x-request-id"]
    assert "access-control-allow-credentials" not in res.headers
    if allowed:
        assert res.headers["access-control-allow-origin"] == origin
    if origin.endswith(".org"):
        assert "access-control-allow-origin" not in res.headers


async def test_error_boundaries(api: FastAPI, client: AsyncClient, log_stream: StringIO) -> None:
    @api.get("/failure")
    async def fail(value: int) -> None:
        raise RuntimeError("sensitive")

    for url, status, code in [
        ("/missing", 404, "NOT_FOUND"),
        ("/failure?value=sensitive", 422, "VALIDATION_ERROR"),
        ("/failure?value=2", 500, "INTERNAL_ERROR"),
    ]:
        response = await client.get(url, headers={"Origin": "http://localhost:3000"})
        error = response.json()["error"]
        assert response.status_code == status
        assert error["code"] == code
        assert error["request_id"] == response.headers["x-request-id"]
        assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
        assert "sensitive" not in response.text
    assert "sensitive" not in log_stream.getvalue()


def test_protocol_diagnostics_redacted(log_stream: StringIO) -> None:
    import logging

    logging.getLogger("mcp.server.transport_security").warning("untrusted secret value")
    record = json.loads(log_stream.getvalue())
    assert record["event"] == "mcp.diagnostic"
    assert "secret" not in log_stream.getvalue()


@pytest.mark.integration
async def test_mcp_route_logged_explicitly(capsys: pytest.CaptureFixture[str]) -> None:
    app = create_app(Settings())
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as c:
            response = await c.post("/mcp")
            assert response.status_code == 401
    entries = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert any(e.get("route") == "/mcp" and e.get("status") == 401 for e in entries)
