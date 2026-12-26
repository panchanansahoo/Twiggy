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
