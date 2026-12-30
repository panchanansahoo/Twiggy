"""Unit tests for non-secret MCP checkout handoff fields and instructions."""

import json

import pytest
from mcp import McpError, types
from pydantic import AnyUrl, SecretStr

from app.core.config import Settings
from app.mcp_server.checkout_app import (
    CHECKOUT_APP_MIME,
    CHECKOUT_APP_URI,
    render_checkout_html,
)
from app.mcp_server.tools import _checkout_url, _handoff, response, specifications
from app.mcp_server.transport import AuthenticatedMCP


def _text_json(result: types.CallToolResult) -> dict[str, object]:
    first = result.content[0]
    assert isinstance(first, types.TextContent)
    parsed = json.loads(first.text)
    assert isinstance(parsed, dict)
    return parsed


def test_checkout_url_derives_from_first_origin_or_relative_path() -> None:
    assert _checkout_url(()) == "/checkout"
    assert _checkout_url(("https://app.example.org", "http://localhost:3000")) == (
        "https://app.example.org/checkout"
    )


def test_handoff_rules_and_secret_stripping() -> None:
    url = "https://app.example.org/checkout"
    assert _handoff("view_cart", {"items": []}, url) is None
    assert _handoff("place_order", {"status": "placed"}, url) is None
    assert _handoff("place_order", {"status": "declined"}, url) is None
    assert _handoff("search_restaurants", {"items": [1]}, url) is None

    cart_handoff = _handoff("view_cart", {"items": [{"id": "1"}]}, url)
    assert cart_handoff is not None and cart_handoff[0] == url

    preview_payload = {
        "confirmation_id": "secret-confirmation",
        "delivery_address": {"address_line": "123 Hidden St"},
        "total_paise": 50000,
    }
    preview_res = response(preview_payload, handoff=_handoff("preview_order", preview_payload, url))
    assert preview_res.structuredContent == preview_payload
    text_json = _text_json(preview_res)
    assert "confirmation_id" not in text_json
    assert "delivery_address" not in text_json
    assert text_json["checkout_url"] == url
    assert "checkout_url" not in preview_payload
    assert isinstance(text_json["checkout_url"], str)
    assert "?" not in text_json["checkout_url"] and "#" not in text_json["checkout_url"]

    challenge_payload = {
        "status": "additional_confirmation_required",
        "challenge_id": "secret-challenge",
        "total_paise": 200100,
    }
    challenge_res = response(
        challenge_payload, handoff=_handoff("place_order", challenge_payload, url)
    )
    assert challenge_res.structuredContent == challenge_payload
    challenge_text = _text_json(challenge_res)
    assert "challenge_id" not in challenge_text
    assert challenge_text["checkout_url"] == url
    assert isinstance(challenge_text["next_action"], str)
    assert "₹2,000" in challenge_text["next_action"]

    failed_res = response(
        {"error": {"code": "EMPTY_CART", "message": "Empty"}},
        failed=True,
        handoff=cart_handoff,
    )
    failed_text = _text_json(failed_res)
    assert "checkout_url" not in failed_text


def test_checkout_descriptions_and_server_instructions_guide_unmediated_hosts() -> None:
    tools = {entry.definition.name: entry.definition for entry in specifications()}
    for name in ("preview_order", "place_order"):
        assert tools[name].meta == {"ui": {"visibility": ["app"], "resourceUri": CHECKOUT_APP_URI}}
        assert "checkout_url" in (tools[name].description or "")
    for name in ("add_usual_to_cart", "clear_all_memories", "apply_profile_preference"):
        assert tools[name].meta == {"ui": {"visibility": ["app"]}}
    mcp = AuthenticatedMCP(
        Settings(
            _env_file=None,
            app_env="test",
            order_worker_enabled=False,
            postgres_password=SecretStr("test-only"),
            jwt_secret=SecretStr("test-signing-key-only-for-unit-tests"),
            cors_origins=("http://localhost:3000",),
        )
    )
    instructions = mcp.manager.app.instructions or ""
    assert "checkout_url" in instructions
    assert "preview_order" in instructions and "place_order" in instructions


async def test_checkout_app_resource_registered_and_self_contained() -> None:
    mcp = AuthenticatedMCP(
        Settings(
            _env_file=None,
            app_env="test",
            order_worker_enabled=False,
            postgres_password=SecretStr("test-only"),
            jwt_secret=SecretStr("test-signing-key-only-for-unit-tests"),
            cors_origins=("http://localhost:3000",),
        )
    )
    server = mcp.manager.app
    list_handler = server.request_handlers[types.ListResourcesRequest]
    listed = await list_handler(types.ListResourcesRequest())
    assert isinstance(listed.root, types.ListResourcesResult)
    assert len(listed.root.resources) == 1
    res = listed.root.resources[0]
    assert str(res.uri) == CHECKOUT_APP_URI
    assert res.mimeType == CHECKOUT_APP_MIME
    assert res.meta == {
        "ui": {
            "csp": {"connectDomains": [], "resourceDomains": []},
            "prefersBorder": True,
        }
    }

    read_handler = server.request_handlers[types.ReadResourceRequest]
    read = await read_handler(
        types.ReadResourceRequest(
            params=types.ReadResourceRequestParams(uri=AnyUrl(CHECKOUT_APP_URI))
        )
    )
    assert isinstance(read.root, types.ReadResourceResult)
    content = read.root.contents[0]
    assert isinstance(content, types.TextResourceContents)
    assert content.mimeType == CHECKOUT_APP_MIME
    assert content.text == render_checkout_html()

    # Security invariants on the embedded guest view.
    html = content.text
    assert "innerHTML" not in html
    assert "localStorage" not in html and "sessionStorage" not in html
    assert "ui/update-model-context" not in html
    assert "http://" not in html and "https://" not in html
    assert "ui/initialize" in html and "2026-01-26" in html
    assert "preview_order" in html and "place_order" in html
    assert "additional_confirmation_required" in html
    assert "event.source !== window.parent" in html

    with pytest.raises(McpError) as exc_info:
        await read_handler(
            types.ReadResourceRequest(
                params=types.ReadResourceRequestParams(uri=AnyUrl("ui://twiggy/other"))
            )
        )
    assert exc_info.value.error.code == -32002
