"""End-to-end LangGraph + MCP tests for remember/forget/recall, A3 profile prompts, and ranking."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from tests.loopback import running_api

pytestmark = pytest.mark.integration


async def test_chat_remember_forget_voice_block_and_profile_save(api: FastAPI) -> None:
    async with running_api(api) as base:
        async with AsyncClient(base_url=base, trust_env=False) as client:
            email = f"mem-{uuid4().hex}@example.com"
            signed = await client.post(
                "/api/auth/signup",
                json={
                    "name": "Memory Tester",
                    "email": email,
                    "password": "StrongPassword!123",
                    "city": "Bengaluru",
                    "diet": "nonveg",
                    "allergens": [],
                    "budget": 1000,
                },
            )
            assert signed.status_code == 201
            headers = {"Authorization": "Bearer " + signed.json()["access_token"]}

            # Explicit soft remember.
            saved = await client.post(
                "/api/chat",
                headers=headers,
                json={"message": "Remember I love South Indian for breakfast"},
            )
            assert saved.status_code == 200
            assert saved.json()["kind"] == "memory_saved"
            cid = saved.json()["conversation_id"]

            # Recall in a brand-new thread proves cross-chat continuity.
            recalled = await client.post(
                "/api/chat",
                headers=headers,
                json={"message": "What do you remember about me?"},
            )
            assert recalled.status_code == 200
            assert recalled.json()["kind"] == "memories"
            assert recalled.json()["conversation_id"] != cid
            assert "South Indian" in recalled.json()["message"]

            # Remember safety change prompts confirmation instead of changing silently.
            ask = await client.post(
                "/api/chat",
                headers=headers,
                json={"message": "Remember I am allergic to peanuts"},
            )
            assert ask.status_code == 200 and ask.json()["kind"] == "profile_save"
            assert (await client.get("/api/profile", headers=headers)).json()["allergens"] == []

            # Voice cannot approve a permanent Profile update.
            voice_try = await client.post(
                "/api/chat",
                headers=headers,
                json={
                    "message": "Yes",
                    "conversation_id": ask.json()["conversation_id"],
                    "reply_to": ask.json()["message_id"],
                    "input_mode": "voice",
                },
            )
            assert voice_try.status_code == 200 and voice_try.json()["kind"] == "clarification"
            assert (await client.get("/api/profile", headers=headers)).json()["allergens"] == []

            # Text confirmation via new prompt updates Profile cleanly.
            ask2 = await client.post(
                "/api/chat",
                headers=headers,
                json={
                    "message": "Remember I am allergic to peanuts",
                    "conversation_id": ask.json()["conversation_id"],
                },
            )
            confirmed = await client.post(
                "/api/chat",
                headers=headers,
                json={
                    "message": "Yes",
                    "conversation_id": ask2.json()["conversation_id"],
                    "reply_to": ask2.json()["message_id"],
                },
            )
            assert confirmed.status_code == 200 and confirmed.json()["kind"] == "profile_updated"
            assert (await client.get("/api/profile", headers=headers)).json()["allergens"] == [
                "peanut"
            ]

            # Loosening warning is triggered and must not happen silently.
            loosen = await client.post(
                "/api/chat",
                headers=headers,
                json={"message": "Remember remove my peanut allergy"},
            )
            assert loosen.status_code == 200
            assert loosen.json()["kind"] == "profile_save"
            assert loosen.json()["data"]["profile_update"]["loosens_safety"] is True
            assert "Warning" in loosen.json()["message"]
            assert (await client.get("/api/profile", headers=headers)).json()["allergens"] == [
                "peanut"
            ]

            # Forget specific note.
            forgot = await client.post(
                "/api/chat",
                headers=headers,
                json={"message": "Forget South Indian"},
            )
            assert forgot.status_code == 200 and forgot.json()["kind"] == "memory_deleted"
            assert forgot.json()["data"]["deleted_count"] == 1

            # Evaluation accounts remain 403 on Profile safety updates via chat.
            ev = await client.post(
                "/api/eval/token",
                json={"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 500},
            )
            ev_h = {"Authorization": "Bearer " + ev.json()["token"]}
            ev_ask = await client.post(
                "/api/chat", headers=ev_h, json={"message": "Remember I am allergic to dairy"}
            )
            assert ev_ask.json()["kind"] == "profile_save"
            ev_deny = await client.post(
                "/api/chat",
                headers=ev_h,
                json={
                    "message": "Yes",
                    "conversation_id": ev_ask.json()["conversation_id"],
                    "reply_to": ev_ask.json()["message_id"],
                },
            )
            assert ev_deny.json()["kind"] == "error"
            assert (await client.get("/api/profile", headers=ev_h)).json()["allergens"] == []
