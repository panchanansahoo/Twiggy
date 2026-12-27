import asyncio
import json
from typing import Any

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.agent.provider import ToolModel, configured_provider
from app.core.config import Settings


def test_default_models_and_override(settings: Settings) -> None:
    groq = settings.model_copy(update={"genie_provider": "groq", "genie_model": ""})
    assert ToolModel(groq).model == "openai/gpt-oss-120b"
    configured = groq.model_copy(update={"genie_model": "openai/gpt-oss-20b"})
    assert ToolModel(configured).model == "openai/gpt-oss-20b"

    gemini = settings.model_copy(update={"genie_provider": "gemini", "genie_model": ""})
    assert ToolModel(gemini).model == "gemini-3.5-flash-lite"

    openrouter = settings.model_copy(update={"genie_provider": "openrouter", "genie_model": ""})
    assert ToolModel(openrouter).model == "openrouter/free"
    assert ToolModel(openrouter).url == "https://openrouter.ai/api/v1/chat/completions"

    ollama = settings.model_copy(update={"genie_provider": "ollama", "genie_model": ""})
    assert ToolModel(ollama).model == "qwen3:4b-instruct-2507-q4_K_M"
    assert ToolModel(ollama).url == "http://127.0.0.1:11434/v1/chat/completions"


def test_colon_model_ids_and_ollama_loopback_validation(settings: Settings) -> None:
    valid = Settings.model_validate(
        {
            **settings.model_dump(),
            "genie_provider": "openrouter",
            "genie_model": "nvidia/nemotron-3.5-lightning:free",
            "ollama_base_url": "http://localhost:11434/v1/",
        }
    )
    assert valid.genie_model == "nvidia/nemotron-3.5-lightning:free"
    assert valid.ollama_base_url == "http://localhost:11434/v1"

    for bad_url in (
        "https://example.com/v1",
        "http://user:pass@127.0.0.1:11434/v1",
        "http://127.0.0.1:11434/v1?x=1",
        "ftp://127.0.0.1:11434/v1",
    ):
        with pytest.raises(ValidationError):
            Settings.model_validate({**settings.model_dump(), "ollama_base_url": bad_url})


def test_configured_provider_allows_keyless_ollama(settings: Settings) -> None:
    no_keys = settings.model_copy(
        update={
            "groq_api_key": SecretStr(""),
            "gemini_api_key": SecretStr(""),
            "openrouter_api_key": SecretStr(""),
        }
    )
    assert configured_provider(no_keys.model_copy(update={"genie_provider": "openrouter"})) is None
    ollama = configured_provider(no_keys.model_copy(update={"genie_provider": "ollama"}))
    assert ollama is not None and ollama.name == "ollama"


@pytest.mark.parametrize("name", ["groq", "gemini", "openrouter", "ollama"])
async def test_model_wire_fixture(
    name: str, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    updates: dict[str, Any] = {"genie_provider": name, "genie_model": "chosen:model"}
    if name != "ollama":
        updates[name + "_api_key"] = SecretStr("test-key")
    config = settings.model_copy(update=updates)
    provider = ToolModel(config)

    async def answer(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        data = kwargs["json"]
        if name == "ollama":
            assert "Authorization" not in kwargs["headers"]
            assert url == "http://127.0.0.1:11434/v1/chat/completions"
        else:
            assert kwargs["headers"]["Authorization"] == "Bearer test-key"
        assert "test-key" not in json.dumps(data)
        assert data["model"] == "chosen:model"
        assert "place_order" not in json.dumps(data)
        if name == "ollama":
            assert data["response_format"]["json_schema"]["name"] == "propose_intent"
            message: dict[str, Any] = {"content": json.dumps({"intent": "search", "query": "dosa"})}
        else:
            assert [t["function"]["name"] for t in data["tools"]] == ["propose_intent"]
            fn = {
                "name": "propose_intent",
                "arguments": json.dumps({"intent": "search", "query": "dosa"}),
            }
            message = {"tool_calls": [{"function": fn}]}
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": message}],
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
        if isinstance(kwargs.get("timeout"), httpx.Timeout):
            raise httpx.ConnectError("unreachable")
        await asyncio.sleep(2)
        raise AssertionError("deadline should cancel the retry")

    monkeypatch.setattr(httpx.AsyncClient, "post", slow)
    with pytest.raises(TimeoutError):
        await provider.predict("find food", "empty cart")


async def test_client_reused_and_closed(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[httpx.AsyncClient] = []

    async def answer(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        seen.append(self)
        fn = {"name": "propose_intent", "arguments": '{"intent":"search"}'}
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": {"tool_calls": [{"function": fn}]}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", answer)
    provider = ToolModel(settings)
    await provider.predict("dosa", "empty cart")
    await provider.predict("idli", "empty cart")
    assert len(seen) == 2 and seen[0] is seen[1] and not seen[0].is_closed
    await provider.aclose()
    assert seen[0].is_closed
