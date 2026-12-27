"""Single-use hashed account tokens for email verification and password reset."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, build_pinned_webhook_target, resolve_public_webhook
from app.core.observability import logger
from app.core.security import Passwords, digest
from app.models.identity import AccountToken, AuthSession, User
from app.services.auth import Principal

Purpose = Literal["verify_email", "reset_password"]


def _require_email_webhook(config: Settings) -> str:
    url = config.email_webhook_url.get_secret_value().strip()
    if not url:
        raise HTTPException(
            503,
            detail={
                "code": "EMAIL_DELIVERY_UNAVAILABLE",
                "message": "Email delivery is not configured.",
            },
        )
    return url


async def _deliver_webhook(
    url: str, *, to_email: str, purpose: Purpose, token: str, expires_at: datetime
) -> None:
    try:
        host, port, pinned_ip = await resolve_public_webhook(url)
        target_url, host_header = build_pinned_webhook_target(url, host, port, pinned_ip)
        async with httpx.AsyncClient(
            timeout=5.0, trust_env=False, follow_redirects=False
        ) as client:
            req = client.build_request(
                "POST",
                target_url,
                json={
                    "to": to_email,
                    "purpose": purpose,
                    "token": token,
                    "expires_at": expires_at.isoformat(),
                },
                headers={"Host": host_header},
                extensions={"sni_hostname": host},
            )
            response = await client.send(req)
            response.raise_for_status()
    except Exception as exc:
        logger.error("email.delivery_failed", extra={"error_type": type(exc).__name__})
        raise HTTPException(
            503,
            detail={
                "code": "EMAIL_DELIVERY_UNAVAILABLE",
                "message": "Email delivery failed.",
            },
        ) from exc


async def deliver_password_reset_background(
    url: str, *, to_email: str, token: str, expires_at: datetime
) -> None:
    try:
        await _deliver_webhook(
            url, to_email=to_email, purpose="reset_password", token=token, expires_at=expires_at
        )
    except HTTPException:
        # Uniform 202 prevents distinguishing registered accounts via delivery failures.
        pass


async def _issue_token(
    db: AsyncSession, config: Settings, user: User, purpose: Purpose
) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    ttl = (
        config.email_verify_ttl_seconds
        if purpose == "verify_email"
        else config.password_reset_ttl_seconds
    )
    expires_at = now + timedelta(seconds=ttl)
    # Invalidate prior unused tokens for the same user and purpose.
    await db.execute(
        update(AccountToken)
        .where(
            AccountToken.user_id == user.id,
            AccountToken.purpose == purpose,
            AccountToken.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    raw = secrets.token_urlsafe(32)
    db.add(
        AccountToken(
            id=uuid4(),
            created_at=now,
            user_id=user.id,
            purpose=purpose,
            token_digest=digest(raw),
            expires_at=expires_at,
        )
    )
    await db.flush()
    return raw, expires_at


async def request_email_verification(
    db: AsyncSession, config: Settings, principal: Principal
) -> None:
    url = _require_email_webhook(config)
    user = await db.scalar(
        select(User).where(User.id == principal.user_id, User.is_evaluation.is_(False))
    )
    if user is None or user.email is None:
        raise HTTPException(400, detail={"code": "INVALID_ACCOUNT", "message": "No email on file."})
    if user.email_verified_at is not None:
        return
    raw, expires_at = await _issue_token(db, config, user, "verify_email")
    await db.commit()
    await _deliver_webhook(
        url, to_email=user.email, purpose="verify_email", token=raw, expires_at=expires_at
    )


async def confirm_email_verification(db: AsyncSession, raw_token: str) -> None:
    now = datetime.now(UTC)
    row = await db.scalar(
        select(AccountToken)
        .where(
            AccountToken.token_digest == digest(raw_token),
            AccountToken.purpose == "verify_email",
        )
        .with_for_update()
    )
    if row is None or row.consumed_at is not None or row.expires_at <= now:
        raise HTTPException(
            400, detail={"code": "INVALID_TOKEN", "message": "Invalid or expired token."}
        )
    row.consumed_at = now
    await db.execute(
        update(User)
        .where(User.id == row.user_id, User.is_evaluation.is_(False))
        .values(email_verified_at=now)
    )
    await db.commit()


async def request_password_reset(
    db: AsyncSession, config: Settings, email: str
) -> tuple[str, str, str, datetime] | None:
    url = _require_email_webhook(config)
    user = await db.scalar(select(User).where(User.email == email, User.is_evaluation.is_(False)))
    if user is None or user.email is None:
        # Uniform response prevents account enumeration.
        return None
    raw, expires_at = await _issue_token(db, config, user, "reset_password")
    await db.commit()
    return url, user.email, raw, expires_at


async def confirm_password_reset(
    db: AsyncSession, passwords: Passwords, raw_token: str, new_password: SecretStr
) -> None:
    now = datetime.now(UTC)
    row = await db.scalar(
        select(AccountToken)
        .where(
            AccountToken.token_digest == digest(raw_token),
            AccountToken.purpose == "reset_password",
        )
        .with_for_update()
    )
    if row is None or row.consumed_at is not None or row.expires_at <= now:
        raise HTTPException(
            400, detail={"code": "INVALID_TOKEN", "message": "Invalid or expired token."}
        )
    row.consumed_at = now
    await db.execute(
        update(AccountToken)
        .where(
            AccountToken.user_id == row.user_id,
            AccountToken.purpose == "reset_password",
            AccountToken.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    encoded = await passwords.hash(new_password)
    await db.execute(
        update(User)
        .where(User.id == row.user_id, User.is_evaluation.is_(False))
        .values(password_hash=encoded)
    )
    # Revoke every active session on password reset.
    await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == row.user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now, refresh_digest=None)
    )
    await db.commit()
