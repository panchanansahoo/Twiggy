"""Real PostgreSQL tests for email verification, password reset, and token cleanup."""

from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.db.session import Database
from app.models.identity import AccountToken, User
from app.services import account_tokens
from app.services.cleanup import cleanup_expired_state


def _account() -> dict[str, str]:
    return {
        "name": "Alex",
        "password": token_urlsafe(24),
        "city": "Pune",
        "email": f"alex-{uuid4().hex}@example.org",
    }


async def test_email_verification_and_password_reset_flow(
    client: httpx.AsyncClient,
    api: FastAPI,
    seeded_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = _account()
    email = data["email"].lower()
    signup = await client.post("/api/auth/signup", json=data)
    assert signup.status_code == 201
    pair = signup.json()
    headers = {"Authorization": f"Bearer {pair['access_token']}"}

    # Fails closed with 503 when EMAIL_WEBHOOK_URL is not configured.
    assert (await client.post("/api/auth/verify-email/request", headers=headers)).status_code == 503
    assert (
        await client.post("/api/auth/password-reset/request", json={"email": email})
    ).status_code == 503

    sent: list[dict[str, str]] = []

    async def fake_deliver(
        url: str, *, to_email: str, purpose: str, token: str, expires_at: datetime
    ) -> None:
        assert url == "https://mail.example.org/hook"
        sent.append({"to": to_email, "purpose": purpose, "token": token})

    monkeypatch.setattr(account_tokens, "_deliver_webhook", fake_deliver)
    orig: Settings = api.state.settings
    api.state.settings = orig.model_copy(
        update={"email_webhook_url": SecretStr("https://mail.example.org/hook")}
    )
    try:
        # Email verification request -> confirm (single use).
        assert (
            await client.post("/api/auth/verify-email/request", headers=headers)
        ).status_code == 202
        assert len(sent) == 1 and sent[0]["purpose"] == "verify_email"
        v_token = sent[0]["token"]
        assert (
            await client.post("/api/auth/verify-email/confirm", json={"token": v_token})
        ).status_code == 204
        # Replay must fail.
        assert (
            await client.post("/api/auth/verify-email/confirm", json={"token": v_token})
        ).status_code == 400
        async with AsyncSession(seeded_engine) as db:
            verified_at = await db.scalar(select(User.email_verified_at).where(User.email == email))
            assert verified_at is not None

        # Already verified returns 202 without sending another email.
        assert (
            await client.post("/api/auth/verify-email/request", headers=headers)
        ).status_code == 202
        assert len(sent) == 1

        # Re-submitting the same email preserves verification; changing it clears it
        # and consumes any unused verification/reset tokens issued for the old email.
        assert (
            await client.patch(
                "/api/profile",
                headers=headers,
                json={"email": email, "current_password": data["password"]},
            )
        ).status_code == 200
        async with AsyncSession(seeded_engine) as db:
            assert (
                await db.scalar(select(User.email_verified_at).where(User.email == email))
            ) is not None
        assert (
            await client.post("/api/auth/password-reset/request", json={"email": email})
        ).status_code == 202
        stale_reset = sent[-1]["token"]
        new_email = f"alex-new-{uuid4().hex}@example.org".lower()
        assert (
            await client.patch(
                "/api/profile",
                headers=headers,
                json={"email": new_email, "current_password": data["password"]},
            )
        ).status_code == 200
        async with AsyncSession(seeded_engine) as db:
            assert (
                await db.scalar(select(User.email_verified_at).where(User.email == new_email))
            ) is None
        assert (
            await client.post(
                "/api/auth/password-reset/confirm",
                json={"token": stale_reset, "new_password": token_urlsafe(24)},
            )
        ).status_code == 400
        email = new_email
        assert (
            await client.post("/api/auth/verify-email/request", headers=headers)
        ).status_code == 202
        assert len(sent) >= 3 and sent[-1]["to"] == new_email

        # Password reset anti-enumeration: unknown email returns identical 202, sends nothing.
        before_unknown = len(sent)
        assert (
            await client.post("/api/auth/password-reset/request", json={"email": "no@example.org"})
        ).status_code == 202
        assert len(sent) == before_unknown

        # Real email issues reset token; second request invalidates the first.
        assert (
            await client.post("/api/auth/password-reset/request", json={"email": email})
        ).status_code == 202
        first_reset = sent[-1]["token"]
        assert (
            await client.post("/api/auth/password-reset/request", json={"email": email})
        ).status_code == 202
        second_reset = sent[-1]["token"]
        new_pw = token_urlsafe(24)

        assert (
            await client.post(
                "/api/auth/password-reset/confirm",
                json={"token": first_reset, "new_password": new_pw},
            )
        ).status_code == 400
        assert (
            await client.post(
                "/api/auth/password-reset/confirm",
                json={"token": second_reset, "new_password": new_pw},
            )
        ).status_code == 204

        # Existing session was revoked; old password fails; new password logs in.
        assert (await client.get("/api/auth/me", headers=headers)).status_code == 401
        assert (
            await client.post(
                "/api/auth/login", json={"email": email, "password": data["password"]}
            )
        ).status_code == 401
        assert (
            await client.post("/api/auth/login", json={"email": email, "password": new_pw})
        ).status_code == 200

        # Cleanup removes old consumed account_tokens.
        database: Database = api.state.database
        future = datetime.now(UTC) + timedelta(days=2)
        async with database.sessions.begin() as db:
            counts = await cleanup_expired_state(
                db,
                api.state.settings.model_copy(update={"eval_cleanup_retention_seconds": 3600}),
                now=future,
            )
        assert counts.account_tokens >= 3
        async with database.sessions() as db:
            assert (await db.scalars(select(AccountToken.id))).all() == []

        # Webhook delivery failure during password reset still returns uniform 202.
        from fastapi import HTTPException

        async def failing_deliver(
            url: str, *, to_email: str, purpose: str, token: str, expires_at: datetime
        ) -> None:
            raise HTTPException(503, detail={"code": "EMAIL_DELIVERY_UNAVAILABLE"})

        monkeypatch.setattr(account_tokens, "_deliver_webhook", failing_deliver)
        assert (
            await client.post("/api/auth/password-reset/request", json={"email": email})
        ).status_code == 202
    finally:
        api.state.settings = orig
