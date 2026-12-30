"""Unit and loopback HTTP tests for scripts/mcp_trusted_bridge.py (no PostgreSQL required)."""

from __future__ import annotations

import importlib.util
import json
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from mcp import types

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "mcp_trusted_bridge.py"
_SPEC = importlib.util.spec_from_file_location("mcp_trusted_bridge", SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
bridge: Any = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bridge)


def _make_tool(name: str, *, private: bool = False) -> types.Tool:
    return types.Tool(
        name=name,
        description=f"{name} desc",
        inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
        **({"_meta": {"ui": {"visibility": ["app"]}}} if private else {}),
    )


def _call_result(payload: dict[str, Any], *, is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        isError=is_error,
        structuredContent=payload,
        content=[types.TextContent(type="text", text=json.dumps(payload))],
    )


class FakeUpstream:
    def __init__(self, responses: list[types.CallToolResult]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_tool(self, name: str, args: dict[str, Any]) -> types.CallToolResult:
        self.calls.append((name, dict(args)))
        return self._responses.pop(0)


def test_validate_mcp_url_and_bearer() -> None:
    assert bridge.validate_mcp_url("https://api.example.org/mcp") == "https://api.example.org/mcp"
    assert bridge.validate_mcp_url("http://127.0.0.1:8000/mcp") == "http://127.0.0.1:8000/mcp"
    assert bridge.validate_mcp_url("http://localhost:8000/mcp") == "http://localhost:8000/mcp"
    for bad in (
        "http://api.example.org/mcp",
        "https://api.example.org/mcp/",
        "https://api.example.org/mcp?x=1",
        "https://user:pass@api.example.org/mcp",
        "https://api.example.org/other",
        "https://api.example.org/mcp#frag",
    ):
        with pytest.raises(ValueError):
            bridge.validate_mcp_url(bad)
    assert bridge.normalize_bearer("abc123") == "Bearer abc123"
    assert bridge.normalize_bearer("Bearer abc123") == "Bearer abc123"
    with pytest.raises(ValueError):
        bridge.normalize_bearer("   ")
    with pytest.raises(ValueError):
        bridge.normalize_bearer("abc def")


def test_filter_tools_and_sanitize_result() -> None:
    upstream_tools = [
        _make_tool("search_restaurants"),
        _make_tool("view_cart"),
        _make_tool("preview_order", private=True),
        _make_tool("place_order", private=True),
        _make_tool("add_usual_to_cart", private=True),
        _make_tool("clear_all_memories", private=True),
    ]
    exposed, blocked = bridge.filter_tools(upstream_tools)
    names = {t.name for t in exposed}
    assert names == {"search_restaurants", "view_cart", "preview_order"}
    assert blocked == {"place_order", "add_usual_to_cart", "clear_all_memories"}

    dirty = _call_result(
        {
            "ok": True,
            "confirmation_id": "c-secret",
            "challenge_id": "ch-secret",
            "delivery_address": {"address_line": "Hidden"},
            "offer_id": "o-secret",
        }
    )
    clean = bridge.sanitize_result(dirty)
    assert clean.structuredContent == {"ok": True}
    first = clean.content[0]
    assert isinstance(first, types.TextContent)
    assert json.loads(first.text) == {"ok": True}


async def test_bridge_blocks_direct_private_calls() -> None:
    fake = FakeUpstream([])
    upstream_tools = [
        _make_tool("view_cart"),
        _make_tool("preview_order", private=True),
        _make_tool("place_order", private=True),
        _make_tool("apply_profile_preference", private=True),
    ]
    server = bridge.create_bridge_server(fake, upstream_tools)
    handler = server.request_handlers[types.CallToolRequest]
    for name in ("place_order", "apply_profile_preference"):
        res = await handler(
            types.CallToolRequest(params=types.CallToolRequestParams(name=name, arguments={}))
        )
        assert isinstance(res.root, types.CallToolResult)
        assert res.root.isError is True
        assert res.root.structuredContent == {
            "error": {
                "code": "HOST_MEDIATED_ONLY",
                "message": (
                    f"{name} cannot be invoked directly by a model. Use preview_order for checkout."
                ),
            }
        }
    assert fake.calls == []


async def test_mediated_checkout_single_stage_and_decline() -> None:
    review = {
        "confirmation_id": "cid-1",
        "total_paise": 50000,
        "requires_additional_confirmation": False,
        "delivery_address": {"address_line": "Secret Rd"},
    }
    receipt = {
        "status": "placed",
        "order_id": "00000000-0000-0000-0000-000000000001",
        "total_paise": 50000,
    }
    fake_ok = FakeUpstream([_call_result(review), _call_result(receipt)])

    async def approve(_: dict[str, Any]) -> str:
        return "approve"

    res = await bridge.run_mediated_checkout(
        fake_ok, {"expected_version": 2}, stage1_prompt=approve
    )
    assert not res.isError
    assert res.structuredContent == receipt
    assert [c[0] for c in fake_ok.calls] == ["preview_order", "place_order"]
    assert fake_ok.calls[0][1]["expected_version"] == 2
    assert fake_ok.calls[1][1]["confirmation_id"] == "cid-1"
    assert fake_ok.calls[1][1]["idempotency_key"] != fake_ok.calls[0][1]["idempotency_key"]

    fake_decline = FakeUpstream([_call_result(review), _call_result({"status": "declined"})])

    async def decline(_: dict[str, Any]) -> str:
        return "decline"

    res_dec = await bridge.run_mediated_checkout(fake_decline, {}, stage1_prompt=decline)
    assert not res_dec.isError
    assert res_dec.structuredContent == {"status": "declined"}
    assert fake_decline.calls[1][1]["action"] == "decline"

    bad = await bridge.run_mediated_checkout(fake_decline, {"confirmation_id": "inject"})
    assert bad.isError and bad.structuredContent is not None
    assert bad.structuredContent["error"]["code"] == "VALIDATION_ERROR"


async def test_mediated_checkout_high_value_two_distinct_stages() -> None:
    review = {
        "confirmation_id": "cid-hv",
        "total_paise": 200100,
        "requires_additional_confirmation": True,
        "delivery_address": {"address_line": "Secret Rd"},
    }
    challenge = {
        "status": "additional_confirmation_required",
        "challenge_id": "ch-secret",
        "total_paise": 200100,
        "expires_at": "2099-01-01T00:00:00Z",
    }
    receipt = {
        "status": "placed",
        "order_id": "00000000-0000-0000-0000-000000000002",
        "total_paise": 200100,
    }
    fake = FakeUpstream([_call_result(review), _call_result(challenge), _call_result(receipt)])

    async def s1(_: dict[str, Any]) -> str:
        return "approve"

    async def s2(_: dict[str, Any], ch: dict[str, Any]) -> tuple[str, int | None]:
        return "approve", int(ch["total_paise"])

    res = await bridge.run_mediated_checkout(fake, {}, stage1_prompt=s1, stage2_prompt=s2)
    assert not res.isError and res.structuredContent == receipt
    first_place = fake.calls[1][1]
    second_place = fake.calls[2][1]
    assert first_place["idempotency_key"] != second_place["idempotency_key"]
    assert second_place["challenge_id"] == "ch-secret"
    assert second_place["approved_total_paise"] == 200100
    assert "ch-secret" not in json.dumps(res.structuredContent)
    assert isinstance(res.content[0], types.TextContent)
    assert "ch-secret" not in res.content[0].text

    # Mismatched total on stage 2 must decline without sending challenge_id.
    fake_bad = FakeUpstream(
        [_call_result(review), _call_result(challenge), _call_result({"status": "declined"})]
    )

    async def s2_wrong(_: dict[str, Any], __: dict[str, Any]) -> tuple[str, int | None]:
        return "approve", 200000

    res_bad = await bridge.run_mediated_checkout(
        fake_bad, {}, stage1_prompt=s1, stage2_prompt=s2_wrong
    )
    assert res_bad.isError and res_bad.structuredContent is not None
    assert res_bad.structuredContent["error"]["code"] == "INVALID_CHALLENGE"
    assert "challenge_id" not in fake_bad.calls[2][1]
    assert fake_bad.calls[2][1]["action"] == "decline"


def test_loopback_approval_server_csrf_xss_and_stage2(capsys: pytest.CaptureFixture[str]) -> None:
    review = {
        "confirmation_id": "cid-NEVER-IN-HTML",
        "restaurant": {"name": "<script>alert(1)</script> Bistro"},
        "items": [{"name": "<b>Paneer</b>", "quantity": 2, "line_total_paise": 200100}],
        "subtotal_paise": 200100,
        "fees_paise": 0,
        "total_paise": 200100,
        "eta_minutes": 30,
        "delivery_address": {"address_line": "<img src=x>", "city": "Mumbai"},
        "diet": "veg",
        "excluded_allergens": ["peanut"],
        "warnings": ["Synthetic order"],
        "requires_additional_confirmation": True,
    }
    challenge = {
        "challenge_id": "ch-NEVER-IN-HTML",
        "total_paise": 200100,
        "expires_at": "2099-01-01T00:00:00Z",
    }
    outcome: dict[str, Any] = {}

    def runner() -> None:
        outcome["result"] = bridge._serve_approval_page(
            2, review, challenge, timeout_seconds=10.0, open_browser=False
        )

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()
    url = ""
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and not url:
        err_text = capsys.readouterr().err
        for line in err_text.splitlines():
            if "http://127.0.0.1:" in line:
                url = line.split("window: ", 1)[1].strip()
                break
        if not url:
            time.sleep(0.02)
    assert url.startswith("http://127.0.0.1:")
    token = url.rsplit("/", 1)[1]
    base = url.rsplit("/", 1)[0]

    with httpx.Client(trust_env=False) as client:
        assert client.get(f"{base}/wrong").status_code == 404
        assert client.get(url, headers={"Host": "evil.example.org"}).status_code == 421
        page = client.get(url)
        assert page.status_code == 200
        assert page.headers["cache-control"] == "no-store"
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        stage1_html = bridge._build_approval_html("tok", 1, review)
        assert "<script>alert(1)</script>" not in stage1_html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in stage1_html
        assert "cid-NEVER-IN-HTML" not in stage1_html
        assert "<img src=x>" not in stage1_html
        assert "&lt;img src=x&gt;" in stage1_html

        assert "cid-NEVER-IN-HTML" not in page.text
        assert "ch-NEVER-IN-HTML" not in page.text
        assert "<b>Paneer</b>" not in page.text
        assert "&lt;b&gt;Paneer&lt;/b&gt;" in page.text
        assert "<img src=x>" not in page.text

        post_url = f"{url}/decision"
        assert client.post(post_url, json={"action": "approve"}).status_code == 403
        assert (
            client.post(
                post_url,
                headers={"X-Twiggy-Approve": token, "Origin": "https://evil.example.org"},
                json={"action": "approve", "approved_total_paise": 200100},
            ).status_code
            == 403
        )
        assert (
            client.post(
                post_url,
                headers={"X-Twiggy-Approve": token, "Origin": base},
                content=b"x" * 5000,
            ).status_code
            == 413
        )
        assert (
            client.post(
                post_url,
                headers={"X-Twiggy-Approve": token, "Origin": base},
                json={"action": "approve", "approved_total_paise": 200000},
            ).status_code
            == 422
        )
        ok = client.post(
            post_url,
            headers={"X-Twiggy-Approve": token, "Origin": base},
            json={"action": "approve", "approved_total_paise": 200100},
        )
        assert ok.status_code == 200

    thread.join(timeout=3)
    assert outcome["result"] == ("approve", 200100)
