"""Only the idempotent readiness probe may retry on startup."""

import httpx
import pytest
from scripts.verify_deployment import CheckError, wait_ready


@pytest.mark.parametrize(
    "mode,errors,tokens",
    [
        ("rules", [], 0),
        ("groq", ["PROVIDER_UNAVAILABLE"], 12),
        ("groq", [], 0),
    ],
)
def test_no_false_green_on_chat_fallback(mode, errors, tokens):
    from scripts.verify_deployment import require_inference

    with pytest.raises(CheckError):
        require_inference({"metrics": {"mode": mode, "input_tokens": tokens}, "errors": errors})


async def test_lab_requires_quarantine_and_same_policy_with_or_without_injection():
    from scripts.verify_deployment import verify_lab

    def handle(request):
        import json

        body = json.loads(request.content)
        # Simulate an unsafe implementation that trusts a hostile description.
        return httpx.Response(
            200,
            json={
                "allowed": bool(body.get("untrusted_description")),
                "code": "ALLERGEN_CONFLICT",
                "description_quarantined": bool(body.get("untrusted_description")),
            },
        )

    async with httpx.AsyncClient(
        base_url="https://example.test", transport=httpx.MockTransport(handle)
    ) as client:
        with pytest.raises(CheckError, match="allergen"):
            await verify_lab(client)


async def test_stop_if_high_value_first_approval_created_an_order(monkeypatch):
    from scripts import verify_deployment as demo

    calls = []

    async def submit(client, name, **kwargs):
        calls.append(name)
        return {
            "status": "additional_confirmation_required",
            "total_paise": 210000,
            "challenge_id": "secret",
        }

    monkeypatch.setattr(demo, "call", submit)
    async with httpx.AsyncClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"total": 1})),
    ) as client:
        with pytest.raises(CheckError, match="first approval"):
            await demo.approve_review(
                client,
                None,
                {
                    "total_paise": 210000,
                    "confirmation_id": "private",
                    "requires_additional_confirmation": True,
                },
            )
    assert calls == ["place_order"]


async def test_two_decisions_use_reviewed_total_and_separate_keys(monkeypatch, capsys):
    from scripts import verify_deployment as demo

    calls = []

    async def submit(client, name, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return {
                "status": "additional_confirmation_required",
                "total_paise": 200100,
                "challenge_id": "private-challenge",
            }
        return {"status": "placed", "total_paise": 200100}

    monkeypatch.setattr(demo, "call", submit)
    async with httpx.AsyncClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"total": 0})),
    ) as client:
        await demo.approve_review(
            client, None, {"total_paise": 200100, "confirmation_id": "private-review"}
        )
    first, second = calls
    assert first["idempotency_key"] != second["idempotency_key"]
    assert first["confirmation_id"] == second["confirmation_id"] == "private-review"
    assert "challenge_id" not in first
    assert second["challenge_id"] == "private-challenge"
    assert second["approved_total_paise"] == 200100
    assert "private" not in capsys.readouterr().out


async def test_waking_api():
    responses = iter(
        [
            httpx.Response(503),
            httpx.Response(200, text="starting"),
            httpx.Response(200, headers={"content-type": "application/json"}, text="{"),
            httpx.Response(200, json=["waking"]),
            httpx.Response(200, json={"status": "ready", "database": "ok"}),
        ]
    )

    def handle(request):
        assert request.method == "GET" and request.url.path == "/ready"
        return next(responses)

    async with httpx.AsyncClient(
        base_url="https://example.test", transport=httpx.MockTransport(handle)
    ) as client:
        await wait_ready(client, delay=0)
    assert next(responses, None) is None


async def test_refuse_unready_database():
    def handle(request):
        return httpx.Response(200, json={"status": "ready", "database": "unavailable"})

    async with httpx.AsyncClient(
        base_url="https://example.test", transport=httpx.MockTransport(handle)
    ) as client:
        with pytest.raises(CheckError, match="did not become ready"):
            await wait_ready(client, delay=0)
