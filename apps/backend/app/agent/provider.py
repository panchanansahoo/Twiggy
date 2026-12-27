"""Groq, Gemini, OpenRouter, and Ollama via OpenAI-compatible structured HTTP interfaces."""

import asyncio
import json
from time import monotonic
from typing import Any, Literal, Protocol
from weakref import WeakKeyDictionary

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.agent.prompts import SYSTEM
from app.core.config import Settings
from app.core.observability import logger

MAX_RESPONSE_BYTES = 65_536
MAX_ARGUMENTS_CHARS = 2_048
MAX_OUTPUT_TOKENS = 512
CIRCUIT_FAILURE_THRESHOLD = 3
CIRCUIT_COOLDOWN_SECONDS = 30.0


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal[
        "search",
        "add",
        "update",
        "replace",
        "remove",
        "cart",
        "clear",
        "preview",
        "track",
        "cancel",
        "repeat",
        "clarify",
    ]
    query: str = Field(default="", max_length=100)
    cuisine: str = Field(default="", max_length=60)
    ordinal: int | None = Field(default=None, ge=1, le=10, strict=True)


def _strip_titles(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _strip_titles(v) for k, v in node.items() if k != "title"}
    if isinstance(node, list):
        return [_strip_titles(item) for item in node]
    return node


_PROPOSAL_SCHEMA: dict[str, object] = _strip_titles(Proposal.model_json_schema())
_OLLAMA_RESPONSE_FORMAT: dict[str, object] = {
    "type": "json_schema",
    "json_schema": {"name": "propose_intent", "strict": True, "schema": _PROPOSAL_SCHEMA},
}
_PROPOSAL_TOOLS: list[dict[str, object]] = [
    {
        "type": "function",
        "function": {
            "name": "propose_intent",
            "description": "Interpret the current request without taking action.",
            "parameters": _PROPOSAL_SCHEMA,
        },
    }
]


class Prediction(BaseModel):
    proposal: Proposal
    input_tokens: int = Field(ge=0, strict=True)
    output_tokens: int = Field(ge=0, strict=True)
    connection_retries: int = Field(default=0, ge=0, le=1)
    provider: str = ""


class CircuitOpenError(RuntimeError):
    """Raised immediately when a provider is cooling down after repeated availability errors."""


class Provider(Protocol):
    name: str

    async def predict(self, text: str, context: str) -> Prediction: ...


class _CircuitBreaker:
    def __init__(
        self,
        threshold: int = CIRCUIT_FAILURE_THRESHOLD,
        cooldown: float = CIRCUIT_COOLDOWN_SECONDS,
    ) -> None:
        self.threshold = threshold
        self.cooldown = cooldown
        self._failures = 0
        self._open_until = 0.0

    def is_open(self) -> bool:
        return self._open_until > monotonic()

    def record_success(self) -> None:
        self._failures = 0
        self._open_until = 0.0

    def record_failure(self, exc: BaseException) -> None:
        trip = isinstance(
            exc,
            (
                httpx.ConnectError,
                httpx.ConnectTimeout,
                httpx.ReadTimeout,
                httpx.PoolTimeout,
                TimeoutError,
            ),
        ) or (
            isinstance(exc, httpx.HTTPStatusError)
            and exc.response.status_code in {429, 500, 502, 503, 504}
        )
        if not trip:
            return
        self._failures += 1
        if self._failures >= self.threshold:
            self._open_until = monotonic() + self.cooldown


async def _read_bounded_json(response: httpx.Response, limit: int) -> dict[str, Any]:
    response.raise_for_status()
    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json" and not content_type.endswith("+json"):
        raise ValueError("Unexpected provider content type")
    advertised = response.headers.get("content-length")
    if advertised and advertised.isascii() and advertised.isdigit() and int(advertised) > limit:
        raise ValueError("Provider response too large")
    buffer = bytearray()
    async for chunk in response.aiter_bytes():
        buffer.extend(chunk)
        if len(buffer) > limit:
            raise ValueError("Provider response too large")
    payload = json.loads(buffer)
    if not isinstance(payload, dict):
        raise ValueError("Invalid provider response")
    return payload


class ToolModel:
    def __init__(self, settings: Settings) -> None:
        self.name: str = settings.genie_provider
        self.key: SecretStr
        if self.name == "groq":
            self.key = settings.groq_api_key
            self.url = "https://api.groq.com/openai/v1/chat/completions"
            self.model = settings.genie_model or "openai/gpt-oss-120b"
        elif self.name == "gemini":
            self.key = settings.gemini_api_key
            self.url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            self.model = settings.genie_model or "gemini-3.5-flash-lite"
        elif self.name == "openrouter":
            self.key = settings.openrouter_api_key
            self.url = "https://openrouter.ai/api/v1/chat/completions"
            self.model = settings.genie_model or "openrouter/free"
        elif self.name == "nvidia":
            self.key = settings.nvidia_api_key
            self.url = (
                settings.nvidia_embedding_base_url or "https://integrate.api.nvidia.com/v1"
            ).rstrip("/") + "/chat/completions"
            self.model = settings.genie_model or "qwen/qwen4-35b-a3b"
        else:
            self.key = SecretStr("")
            self.url = settings.ollama_base_url.rstrip("/") + "/chat/completions"
            self.model = settings.genie_model or "qwen3:4b-instruct-2507-q4_K_M"
        self.timeout = settings.genie_timeout_seconds
        self._breaker = _CircuitBreaker()
        self._clients: WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = (
            WeakKeyDictionary()
        )

    def _client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        client = self._clients.get(loop)
        if client is None or client.is_closed:
            client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout, pool=min(2.0, self.timeout / 2)),
                trust_env=False,
                follow_redirects=False,
                limits=httpx.Limits(
                    max_connections=20,
                    max_keepalive_connections=10,
                    keepalive_expiry=60,
                ),
            )
            self._clients[loop] = client
        return client

    async def aclose(self) -> None:
        loop = asyncio.get_running_loop()
        client = self._clients.pop(loop, None)
        if client is not None and not client.is_closed:
            await client.aclose()

    def _build_request(self, text: str, context: str) -> dict[str, object]:
        request: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps({"context": context, "message": text})},
            ],
            "temperature": 0,
        }
        if self.name == "ollama":
            # Ollama enforces json_schema grammar strictly, whereas small local
            # models may ignore tool_choice="required" on short action turns.
            request["response_format"] = _OLLAMA_RESPONSE_FORMAT
            request["max_tokens"] = MAX_OUTPUT_TOKENS
        else:
            request["tools"] = _PROPOSAL_TOOLS
            request["tool_choice"] = "required"
            if self.name == "groq":
                request["max_completion_tokens"] = MAX_OUTPUT_TOKENS
                if self.model.startswith("openai/gpt-oss"):
                    request["reasoning_effort"] = "low"
            else:
                request["max_tokens"] = MAX_OUTPUT_TOKENS
        return request

    async def _predict(self, text: str, context: str, *, budget_seconds: float) -> Prediction:
        if self._breaker.is_open():
            raise CircuitOpenError(f"{self.name} circuit open")
        request = self._build_request(text, context)
        token = self.key.get_secret_value().strip()
        headers = {"Authorization": "Bearer " + token} if token else {}
        retries = 0
        # A connection failure precedes request transmission. Never replay a sent
        # request, a model response, a client chat POST or a Commerce operation.
        client = self._client()
        try:
            async with asyncio.timeout(budget_seconds):
                try:
                    async with client.stream(
                        "POST",
                        self.url,
                        json=request,
                        headers=headers,
                        timeout=httpx.Timeout(
                            budget_seconds,
                            connect=budget_seconds / 3,
                            pool=min(2.0, budget_seconds / 2),
                        ),
                    ) as response:
                        result = await _read_bounded_json(response, MAX_RESPONSE_BYTES)
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    retries = 1
                    await asyncio.sleep(min(0.2, budget_seconds / 10))
                    async with client.stream(
                        "POST", self.url, json=request, headers=headers, timeout=budget_seconds
                    ) as response:
                        result = await _read_bounded_json(response, MAX_RESPONSE_BYTES)
        except Exception as exc:
            self._breaker.record_failure(exc)
            raise
        self._breaker.record_success()
        message = result["choices"][0]["message"]
        if self.name == "ollama":
            arguments = message.get("content")
            if not isinstance(arguments, str) or not arguments.strip():
                raise ValueError("Missing structured proposal")
        else:
            calls = message.get("tool_calls") or []
            if len(calls) != 1 or calls[0]["function"]["name"] != "propose_intent":
                raise ValueError("Unexpected tool")
            arguments = calls[0]["function"]["arguments"]
        if not isinstance(arguments, str) or len(arguments) > MAX_ARGUMENTS_CHARS:
            raise ValueError("Invalid tool arguments")
        usage = result["usage"]
        prompt_tokens = usage["prompt_tokens"]
        completion_tokens = usage["completion_tokens"]
        if (
            type(prompt_tokens) is not int
            or type(completion_tokens) is not int
            or prompt_tokens < 0
            or completion_tokens < 0
        ):
            raise ValueError("Invalid usage metadata")
        return Prediction(
            proposal=Proposal.model_validate_json(arguments),
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
            connection_retries=retries,
            provider=self.name,
        )

    async def predict(self, text: str, context: str) -> Prediction:
        return await self._predict(text, context, budget_seconds=self.timeout)


class FallbackProvider:
    def __init__(self, providers: tuple[ToolModel, ...]) -> None:
        if not providers:
            raise ValueError("At least one provider is required")
        self.providers = providers
        self.name = providers[0].name
        self.timeout = max(p.timeout for p in providers)

    async def aclose(self) -> None:
        for model in self.providers:
            await model.aclose()

    async def predict(self, text: str, context: str) -> Prediction:
        deadline = monotonic() + self.timeout
        last_error: Exception | None = None
        for index, model in enumerate(self.providers):
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            has_more = index < len(self.providers) - 1
            budget = (
                min(model.timeout, max(0.5, remaining * 0.55))
                if has_more and remaining > 0.6
                else min(model.timeout, remaining)
            )
            try:
                return await model._predict(text, context, budget_seconds=budget)
            except Exception as exc:
                last_error = exc
                if has_more:
                    extra: dict[str, object] = {
                        "provider": model.name,
                        "error_type": type(exc).__name__,
                        "circuit_open": isinstance(exc, CircuitOpenError),
                    }
                    if isinstance(exc, httpx.HTTPStatusError):
                        extra["status"] = exc.response.status_code
                    logger.warning("genie.provider_failed", extra=extra)
        assert last_error is not None
        raise last_error


def _has_credentials(model: ToolModel) -> bool:
    return model.name == "ollama" or bool(model.key.get_secret_value().strip())


def configured_provider(settings: Settings) -> Provider | None:
    candidates: list[ToolModel] = []
    seen: set[str] = set()
    primary = ToolModel(settings)
    if _has_credentials(primary):
        candidates.append(primary)
        seen.add(primary.name)
    for name in settings.genie_fallback_providers:
        if name in seen:
            continue
        fallback = ToolModel(
            settings.model_copy(update={"genie_provider": name, "genie_model": ""})
        )
        if _has_credentials(fallback):
            candidates.append(fallback)
            seen.add(name)
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    return FallbackProvider(tuple(candidates))
