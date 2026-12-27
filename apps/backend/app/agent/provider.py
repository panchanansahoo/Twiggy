"""Groq and Gemini through their OpenAI-compatible tool-calling HTTP interfaces."""

import asyncio
import json
from typing import Literal, Protocol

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
        else:
            self.key = settings.gemini_api_key
            self.url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            self.model = settings.genie_model or "gemini-helium"
        self.timeout = settings.genie_timeout_seconds

    async def predict(self, text: str, context: str) -> Prediction:
        schema = Proposal.model_json_schema()
        request = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps({"context": context, "message": text})},
            ],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "propose_intent",
                        "description": "Interpret the current request without taking action.",
                        "parameters": schema,
                    },
                }
            ],
            "tool_choice": "required",
            "temperature": 0,
        }
        headers = {"Authorization": "Bearer " + self.key.get_secret_value()}
        retries = 0
        # A connection failure precedes request transmission. Never replay a sent
        # request, a model response, a client chat POST or a Commerce operation.
        async with (
            asyncio.timeout(self.timeout),
            httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client,
        ):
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
                response = await client.post(self.url, json=request, headers=headers)
            response.raise_for_status()
            result = response.json()
        calls = result["choices"][0]["message"]["tool_calls"]
        if len(calls) != 1 or calls[0]["function"]["name"] != "propose_intent":
            raise ValueError("Unexpected tool")
        return Prediction(
            proposal=Proposal.model_validate_json(calls[0]["function"]["arguments"]),
            input_tokens=result["usage"]["prompt_tokens"],
            output_tokens=result["usage"]["completion_tokens"],
            connection_retries=retries,
        )


def configured_provider(settings: Settings) -> Provider | None:
    model = ToolModel(settings)
    return model if model.key.get_secret_value().strip() else None
