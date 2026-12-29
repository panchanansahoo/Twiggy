import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.agent.provider import (
    _PROPOSAL_SCHEMA,
    CircuitOpenError,
    FallbackProvider,
    ToolModel,
    configured_provider,
)
from app.core.config import Settings


class _ChunkStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk


def _mock_stream(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[..., Awaitable[httpx.Response]],
) -> None:
    @asynccontextmanager
    async def fake_stream(
        self: httpx.AsyncClient, method: str, url: str, **kwargs: Any
    ) -> AsyncIterator[httpx.Response]:
        assert method == "POST"
        yield await handler(self, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "stream", fake_stream)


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

    nvidia = settings.model_copy(update={"genie_provider": "nvidia", "genie_model": ""})
    assert ToolModel(nvidia).model == "qwen/qwen4-35b-a3b"
    assert ToolModel(nvidia).url == "https://integrate.api.nvidia.com/v1/chat/completions"


def test_proposal_schema_omits_redundant_titles() -> None:
    assert "title" not in json.dumps(_PROPOSAL_SCHEMA)
    assert _PROPOSAL_SCHEMA["additionalProperties"] is False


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
            "genie_fallback_providers": (),
        }
    )
    assert configured_provider(no_keys.model_copy(update={"genie_provider": "openrouter"})) is None
    ollama = configured_provider(no_keys.model_copy(update={"genie_provider": "ollama"}))
    assert ollama is not None and ollama.name == "ollama"

    with_fallback = no_keys.model_copy(
        update={
            "genie_provider": "groq",
            "groq_api_key": SecretStr("groq-key"),
            "gemini_api_key": SecretStr("gemini-key"),
            "genie_fallback_providers": ("gemini", "openrouter"),
        }
    )
    provider = configured_provider(with_fallback)
    assert isinstance(provider, FallbackProvider)
    assert [p.name for p in provider.providers] == ["groq", "gemini"]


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

    _mock_stream(monkeypatch, answer)
    result = await provider.predict("show dosa", "empty cart")
    assert result.proposal.query == "dosa" and result.input_tokens == 55
    assert result.provider == name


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

    _mock_stream(monkeypatch, answer)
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

    _mock_stream(monkeypatch, unreachable)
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

    _mock_stream(monkeypatch, slow)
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

    _mock_stream(monkeypatch, answer)
    provider = ToolModel(settings)
    await provider.predict("dosa", "empty cart")
    await provider.predict("idli", "empty cart")
    assert len(seen) == 2 and seen[0] is seen[1] and not seen[0].is_closed
    await provider.aclose()
    assert seen[0].is_closed


async def test_provider_payload_bounds_and_redirect_disabled(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen_payloads: list[tuple[str, dict[str, Any]]] = []

    async def answer(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        assert self.follow_redirects is False
        seen_payloads.append((url, kwargs["json"]))
        if "ollama" in kwargs["json"]["model"]:
            msg: dict[str, Any] = {"content": '{"intent":"search"}'}
        else:
            msg = {
                "tool_calls": [
                    {"function": {"name": "propose_intent", "arguments": '{"intent":"search"}'}}
                ]
            }
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": msg}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    _mock_stream(monkeypatch, answer)
    for updates in (
        {"genie_provider": "groq", "genie_model": "openai/gpt-oss-120b"},
        {"genie_provider": "groq", "genie_model": "qwen/qwen3.8-27b"},
        {"genie_provider": "gemini", "genie_model": "gemini-3.5-flash-lite"},
        {"genie_provider": "openrouter", "genie_model": "openrouter/free"},
        {"genie_provider": "ollama", "genie_model": "ollama-local"},
    ):
        await ToolModel(settings.model_copy(update=updates)).predict("show dosa", "empty")

    assert seen_payloads[0][1]["max_completion_tokens"] == 512
    assert seen_payloads[0][1]["reasoning_effort"] == "low"
    assert seen_payloads[1][1]["max_completion_tokens"] == 512
    assert "reasoning_effort" not in seen_payloads[1][1]
    for _, payload in seen_payloads[2:]:
        assert payload["max_tokens"] == 512
        assert "reasoning_effort" not in payload


@pytest.mark.parametrize(
    "body",
    [
        {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {"function": {"name": "propose_intent", "arguments": "x" * 3000}}
                        ]
                    }
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        },
        {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "propose_intent",
                                    "arguments": '{"intent":"search"}',
                                }
                            }
                        ]
                    }
                }
            ],
            "usage": {"prompt_tokens": True, "completion_tokens": 1},
        },
        {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "propose_intent",
                                    "arguments": '{"intent":"search"}',
                                }
                            }
                        ]
                    }
                }
            ],
            "usage": {"prompt_tokens": -1, "completion_tokens": 1},
        },
        {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "propose_intent",
                                    "arguments": '{"intent":"search"}',
                                }
                            }
                        ]
                    }
                }
            ],
            "usage": {"prompt_tokens": "5", "completion_tokens": 1},
        },
    ],
)
async def test_provider_rejects_malformed_usage_and_oversized_arguments(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, body: dict[str, Any]
) -> None:
    async def answer(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(200, request=httpx.Request("POST", url), json=body)

    _mock_stream(monkeypatch, answer)
    with pytest.raises(ValueError):
        await ToolModel(settings).predict("show dosa", "empty")


async def test_provider_rejects_non_json_and_streaming_oversize(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def html(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            headers={"content-type": "text/html"},
            content=b"<html>bad</html>",
        )

    _mock_stream(monkeypatch, html)
    with pytest.raises(ValueError, match="content type"):
        await ToolModel(settings).predict("show dosa", "empty")

    async def chunked_huge(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            headers={"content-type": "application/json"},
            stream=_ChunkStream([b"{" + b" " * 40_000, b" " * 40_000 + b"}"]),
        )

    _mock_stream(monkeypatch, chunked_huge)
    with pytest.raises(ValueError, match="too large"):
        await ToolModel(settings).predict("show dosa", "empty")


async def test_fallback_provider_and_circuit_breaker(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    async def answer(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        calls.append(url)
        if "groq.com" in url:
            return httpx.Response(
                503,
                request=httpx.Request("POST", url),
                headers={"content-type": "application/json"},
                content=b'{"error":"overloaded"}',
            )
        fn = {"name": "propose_intent", "arguments": '{"intent":"search","query":"dosa"}'}
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": {"tool_calls": [{"function": fn}]}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 4},
            },
        )

    _mock_stream(monkeypatch, answer)
    primary = ToolModel(
        settings.model_copy(update={"genie_provider": "groq", "groq_api_key": SecretStr("k1")})
    )
    secondary = ToolModel(
        settings.model_copy(update={"genie_provider": "gemini", "gemini_api_key": SecretStr("k2")})
    )
    combo = FallbackProvider((primary, secondary))
    for _ in range(4):
        result = await combo.predict("show dosa", "empty")
        assert result.provider == "gemini" and result.proposal.query == "dosa"
    # After 3 consecutive 503s, the 4th call must skip Groq completely via open circuit.
    assert sum("groq.com" in url for url in calls) == 3
    assert sum("googleapis.com" in url for url in calls) == 4
    await combo.aclose()

    # Single-provider circuit breaker fails fast with CircuitOpenError once open.
    single = ToolModel(
        settings.model_copy(update={"genie_provider": "groq", "groq_api_key": SecretStr("k1")})
    )

    async def down(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(503, request=httpx.Request("POST", url))

    _mock_stream(monkeypatch, down)
    for _ in range(3):
        with pytest.raises(httpx.HTTPStatusError):
            await single.predict("show dosa", "empty")
    with pytest.raises(CircuitOpenError):
        await single.predict("show dosa", "empty")


async def test_circuit_breaker_honors_retry_after_on_429(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    async def limited(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            429,
            request=httpx.Request("POST", url),
            headers={"Retry-After": "45"},
        )

    _mock_stream(monkeypatch, limited)
    single = ToolModel(
        settings.model_copy(update={"genie_provider": "groq", "groq_api_key": SecretStr("k1")})
    )
    # Explicit Retry-After on HTTP 429 opens the circuit immediately instead of hammering 3 times.
    with pytest.raises(httpx.HTTPStatusError):
        await single.predict("show dosa", "empty")
    assert calls == 1
    assert single._breaker.is_open()
    with pytest.raises(CircuitOpenError):
        await single.predict("show dosa", "empty")
    assert calls == 1


async def test_drain_owner_deletes_requeues_failures_and_bounds_batch() -> None:
    from collections import deque
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.workers.orders import drain_owner_deletes

    owners = [uuid4() for _ in range(7)]
    pending = deque(owners)
    store = AsyncMock()
    store.enabled = True
    results: list[bool | Exception] = [True, False, RuntimeError("boom"), True, True]

    async def side_effect(owner: object) -> bool:
        outcome = results.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    store.delete_owner.side_effect = side_effect
    deleted = await drain_owner_deletes(pending, store, batch_size=5)
    assert deleted == 3
    assert store.delete_owner.await_count == 5
    # Two remaining untried + two failed owners stay queued for the next tick.
    assert list(pending) == [owners[5], owners[6], owners[1], owners[2]]
