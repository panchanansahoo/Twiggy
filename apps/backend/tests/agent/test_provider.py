import asyncio
import json
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.agent.provider import ToolModel
from app.core.config import Settings


def test_default_groq_model_and_override(settings: Settings) -> None:
    defaults = settings.model_copy(update={"genie_provider": "groq", "genie_model": ""})
    assert ToolModel(defaults).model == "openai/gpt-oss-120b"
    configured = defaults.model_copy(update={"genie_model": "openai/gpt-oss-20b"})
    assert ToolModel(configured).model == "openai/gpt-oss-20b"


@pytest.mark.parametrize("name", ["groq", "gemini"])
async def test_model_wire_fixture(
    name: str, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = settings.model_copy(
        update={
            "genie_provider": name,
            name + "_api_key": SecretStr("test-key"),
            "genie_model": "chosen-model",
        }
    )
    provider = ToolModel(config)

    async def answer(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        data = kwargs["json"]
        assert kwargs["headers"]["Authorization"] == "Bearer test-key"
        assert "test-key" not in json.dumps(data)
        assert data["model"] == "chosen-model"
        assert [t["function"]["name"] for t in data["tools"]] == ["propose_intent"]
        assert "place_order" not in json.dumps(data)
        fn = {
            "name": "propose_intent",
            "arguments": json.dumps({"intent": "search", "query": "dosa"}),
        }
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": {"tool_calls": [{"function": fn}]}}],
                "usage": {"prompt_tokens": 55, "completion_tokens": 4},
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", answer)
    result = await provider.predict("show dosa", "empty cart")
    assert result.proposal.query == "dosa" and result.input_tokens == 55


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ConnectTimeout])
async def test_retry_once_before_transmission(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, failure: type[httpx.RequestError]
) -> None:
    requests: list[dict[str, Any]] = []

    async def answer(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        requests.append(kwargs["json"])
        if len(requests) == 1:
            raise failure("connection failed")
        fn = {"name": "propose_intent", "arguments": '{"intent":"search"}'}
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": {"tool_calls": [{"function": fn}]}}],
                "usage": {"prompt_tokens": 9, "completion_tokens": 3},
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", answer)
    result = await ToolModel(settings).predict("find food", "empty cart")
    assert len(requests) == 2 and requests[0] == requests[1]
    assert result.connection_retries == 1 and result.input_tokens == 9


@pytest.mark.parametrize(
    ("error", "attempts"),
    [(httpx.ConnectTimeout, 2), (httpx.ReadTimeout, 1), (httpx.WriteError, 1)],
)
async def test_no_ambiguous_replay(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    error: type[httpx.RequestError],
    attempts: int,
) -> None:
    count = 0

    async def unreachable(*args: Any, **kwargs: Any) -> httpx.Response:
        nonlocal count
        count += 1
        raise error("network failure")

    monkeypatch.setattr(httpx.AsyncClient, "post", unreachable)
    with pytest.raises(error):
        await ToolModel(settings).predict("find food", "empty cart")
    assert count == attempts


async def test_connection_retry_shares_deadline(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = ToolModel(settings.model_copy(update={"genie_timeout_seconds": 0.2}))

    async def slow(*args: Any, **kwargs: Any) -> httpx.Response:
        if "timeout" in kwargs:
            raise httpx.ConnectError("unreachable")
        await asyncio.sleep(2)
        raise AssertionError("deadline should cancel the retry")

    monkeypatch.setattr(httpx.AsyncClient, "post", slow)
    with pytest.raises(TimeoutError):
        await provider.predict("find food", "empty cart")
