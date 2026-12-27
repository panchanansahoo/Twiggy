import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import decode, digest, sign, unauthorized
from app.models.identity import AuthSession, User
from app.schemas.identity import Tokens


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    session_id: UUID
    is_evaluation: bool


def token_pair(config: Settings, family: AuthSession) -> Tokens:
    refresh = sign(config, family, "refresh")
    family.refresh_digest = digest(refresh)
    seconds = int(family.expires_at.timestamp()) - int(datetime.now(UTC).timestamp())
    return Tokens(
        access_token=sign(config, family, "access"),
        refresh_token=refresh,
        expires_in=min(seconds, config.access_ttl_seconds),
    )


MAX_ACTIVE_SESSIONS = 20


async def open_session(db: AsyncSession, config: Settings, user: User) -> AuthSession:
    now = datetime.now(UTC)
    if not user.is_evaluation:
        # Serialize concurrent logins against the per-user active-session cap.
        await db.scalar(select(User.id).where(User.id == user.id).with_for_update())
        active = (
            await db.scalars(
                select(AuthSession)
                .where(
                    AuthSession.user_id == user.id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > now,
                )
                .order_by(AuthSession.created_at.desc(), AuthSession.id.desc())
                .with_for_update()
            )
        ).all()
        for stale in active[MAX_ACTIVE_SESSIONS - 1 :]:
            stale.revoked_at = now
            stale.refresh_digest = None
    lifetime = config.eval_ttl_seconds if user.is_evaluation else config.refresh_ttl_seconds
    family = AuthSession(user_id=user.id, expires_at=now + timedelta(seconds=lifetime))
    db.add(family)
    await db.flush()
    return family


async def authenticate(request: Request, db: AsyncSession) -> Principal:
    values = request.headers.getlist("authorization")
    if len(values) != 1:
        raise unauthorized()
    scheme, _, raw = values[0].partition(" ")
    if scheme.lower() != "bearer" or not raw or " " in raw:
        raise unauthorized()
    claims = decode(request.app.state.settings, raw, "access")
    statement = (
        select(User.is_evaluation)
        .join(AuthSession)
        .where(
            User.id == claims.sub,
            AuthSession.id == claims.sid,
            AuthSession.generation == claims.ver,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(UTC),
        )
    )
    evaluation = await db.scalar(statement)
    if evaluation is None:
        raise unauthorized()
    return Principal(claims.sub, claims.sid, evaluation)


async def rotate(db: AsyncSession, config: Settings, raw: str) -> Tokens:
    claims = decode(config, raw, "refresh")
    family = await db.scalar(
        select(AuthSession)
        .where(AuthSession.id == claims.sid, AuthSession.user_id == claims.sub)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if (
        family is None
        or family.revoked_at
        or family.expires_at <= now
        or family.refresh_digest is None
        or claims.exp <= int(now.timestamp())
    ):
        raise unauthorized()
    if family.generation != claims.ver or not secrets.compare_digest(
        family.refresh_digest, digest(raw)
    ):
        # A valid, previously issued refresh was reused. Persist revocation even on 401.
        family.revoked_at = now
        family.refresh_digest = None
        await db.commit()
        raise unauthorized()
    family.generation += 1
    pair = token_pair(config, family)
    await db.commit()
    return pair
