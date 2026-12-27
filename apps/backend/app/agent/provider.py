"""Groq and Gemini through their OpenAI-compatible tool-calling HTTP interfaces."""

import asyncio
import json
from typing import Literal, Protocol
from weakref import WeakKeyDictionary

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.agent.prompts import SYSTEM
from app.core.config import Settings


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


class Prediction(BaseModel):
    proposal: Proposal
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    connection_retries: int = Field(default=0, ge=0, le=1)


class Provider(Protocol):
    name: str

    async def predict(self, text: str, context: str) -> Prediction: ...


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
        else:
            self.key = SecretStr("")
            self.url = settings.ollama_base_url.rstrip("/") + "/chat/completions"
            self.model = settings.genie_model or "qwen3:4b-instruct-2507-q4_K_M"
        self.timeout = settings.genie_timeout_seconds
        self._clients: WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = (
            WeakKeyDictionary()
        )

    def _client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        client = self._clients.get(loop)
        if client is None or client.is_closed:
            client = httpx.AsyncClient(
                timeout=self.timeout,
                trust_env=False,
                limits=httpx.Limits(
                    max_connections=10,
                    max_keepalive_connections=5,
                    keepalive_expiry=30,
                ),
            )
            self._clients[loop] = client
        return client

    async def aclose(self) -> None:
        loop = asyncio.get_running_loop()
        client = self._clients.pop(loop, None)
        if client is not None and not client.is_closed:
            await client.aclose()

    async def predict(self, text: str, context: str) -> Prediction:
        schema = Proposal.model_json_schema()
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
            request["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "propose_intent", "strict": True, "schema": schema},
            }
        else:
            request["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": "propose_intent",
                        "description": "Interpret the current request without taking action.",
                        "parameters": schema,
                    },
                }
            ]
            request["tool_choice"] = "required"
        token = self.key.get_secret_value().strip()
        headers = {"Authorization": "Bearer " + token} if token else {}
        retries = 0
        # A connection failure precedes request transmission. Never replay a sent
        # request, a model response, a client chat POST or a Commerce operation.
        client = self._client()
        async with asyncio.timeout(self.timeout):
            try:
                response = await client.post(
                    self.url,
                    json=request,
                    headers=headers,
                    timeout=httpx.Timeout(self.timeout, connect=self.timeout / 3),
                )
            except (httpx.ConnectError, httpx.ConnectTimeout):
                retries = 1
                await asyncio.sleep(min(0.2, self.timeout / 10))
                response = await client.post(
                    self.url, json=request, headers=headers, timeout=self.timeout
                )
            response.raise_for_status()
            result = response.json()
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
        return Prediction(
            proposal=Proposal.model_validate_json(arguments),
            input_tokens=result["usage"]["prompt_tokens"],
            output_tokens=result["usage"]["completion_tokens"],
            connection_retries=retries,
        )


def configured_provider(settings: Settings) -> Provider | None:
    model = ToolModel(settings)
    return model if model.name == "ollama" or model.key.get_secret_value().strip() else None
