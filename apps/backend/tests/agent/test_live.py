"""Opt-in external inference. Never substitutes the fixture or local fallback."""

import os
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI

from app.agent.provider import configured_provider
from app.core.config import Settings
from tests.agent.test_chat import Chat, token
from tests.loopback import running_api


@pytest.mark.live_provider
@pytest.mark.integration
@pytest.mark.skipif(os.getenv("GENIE_LIVE") != "1", reason="set GENIE_LIVE=1 and a provider key")
async def test_live_discovery(api: FastAPI) -> None:
    provider = configured_provider(Settings())
    if provider is None:
        pytest.skip("selected provider has no API key")
    api.state.genie_provider = provider
    async with running_api(api) as url:
        api.state.genie_mcp_port = urlsplit(url).port
        async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=45) as http:
            c = Chat(http, await token(http))
            result = await c.ask("Show vegetarian dosa options at R001")
            assert result["metrics"]["mode"] == provider.name and not result["errors"]
            assert result["metrics"]["input_tokens"] > 0
            assert result["kind"] == "options"
            assert all("dosa" in d["name"].casefold() for d in result["data"]["dishes"])
