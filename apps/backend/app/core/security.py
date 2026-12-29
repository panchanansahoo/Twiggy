"""Credential primitives shared by the FastAPI and MCP adapters."""

import asyncio
import secrets
import threading
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type
from fastapi import HTTPException
from jwt.utils import base64url_decode, base64url_encode
from pydantic import BaseModel, ConfigDict, SecretStr, StrictInt, ValidationError

from app.core.config import Settings
from app.models.identity import AuthSession

_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
_DUMMY_LOCK = threading.Lock()
_DUMMY_HASH: str | None = None


def _dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        with _DUMMY_LOCK:
            if _DUMMY_HASH is None:
                _DUMMY_HASH = _HASHER.hash(secrets.token_urlsafe(32))
    return _DUMMY_HASH


class Passwords:
    def __init__(self) -> None:
        self._hasher = _HASHER
        self._slots = asyncio.Semaphore(4)

    async def hash(self, password: SecretStr) -> str:
        async with self._slots:
            return await asyncio.to_thread(self._hasher.hash, password.get_secret_value())

    async def matches(self, password: SecretStr, encoded: str | None) -> bool:
        async with self._slots:
            try:
                target = encoded if encoded is not None else await asyncio.to_thread(_dummy_hash)
                valid = await asyncio.to_thread(
                    self._hasher.verify, target, password.get_secret_value()
                )
                return valid and encoded is not None
            except (VerificationError, InvalidHashError):
                return False


class Claims(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    sub: UUID
    sid: UUID
    jti: UUID
    use: Literal["access", "refresh"]
    ver: StrictInt
    iat: StrictInt
    nbf: StrictInt
    exp: StrictInt
    iss: str
    aud: str


def unauthorized() -> HTTPException:
    return HTTPException(401, headers={"WWW-Authenticate": "Bearer"})


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def sign(
    config: Settings,
    session: AuthSession,
    use: Literal["access", "refresh"],
    *,
    evaluation: bool = False,
) -> str:
    now = datetime.now(UTC)
    expiry = session.expires_at
    if use == "access" and not evaluation:
        expiry = min(expiry, now + timedelta(seconds=config.access_ttl_seconds))
    return jwt.encode(
        {
            "iss": config.jwt_issuer,
            "aud": config.jwt_audience,
            "sub": str(session.user_id),
            "sid": str(session.id),
            "jti": str(uuid4()),
            "use": use,
            "ver": session.generation,
            "iat": now,
            "nbf": now,
            "exp": expiry,
        },
        config.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )


def decode(config: Settings, raw: str, use: Literal["access", "refresh"]) -> Claims:
    if len(raw) > 4096 or not raw.isascii():
        raise unauthorized()
    try:
        # Reject alternate encodings before comparing single-use token digests.
        parts = raw.encode("ascii").split(b".")
        if len(parts) != 3 or any(base64url_encode(base64url_decode(p)) != p for p in parts):
            raise unauthorized()
        payload = jwt.decode(
            raw,
            config.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            issuer=config.jwt_issuer,
            audience=config.jwt_audience,
            options={"require": list(Claims.model_fields), "strict_aud": True},
        )
        claims = Claims.model_validate(payload)
        if claims.use != use:
            raise unauthorized()
        return claims
    except (
        jwt.InvalidTokenError,
        ValidationError,
        ValueError,
        TypeError,
        OverflowError,
        RecursionError,
    ) as exc:
        raise unauthorized() from exc
