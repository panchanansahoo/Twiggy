"""Owner-scoped retry ledger. No raw idempotency keys or confirmation secrets at rest."""

import base64
import hmac
import json
import secrets
from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import select

from app.core.security import digest
from app.guardrails.errors import Code, Denied
from app.models.commerce import CheckoutRequest
from app.models.identity import UserProfile
from app.schemas.orders import Placement, PreviewRequest
from app.services.cart import CartService


def fingerprint(data: PreviewRequest | Placement) -> str:
    if isinstance(data, PreviewRequest):
        return digest(f"preview:{data.expected_version}")
    return digest(
        json.dumps(
            [
                "place",
                data.action,
                data.confirmation_id.get_secret_value(),
                data.challenge_id.get_secret_value() if data.challenge_id else None,
                data.approved_total_paise,
            ]
        )
    )


@dataclass(frozen=True)
class Ticket:
    service: CartService
    key: str | None
    request_digest: str
    nonce: UUID
    previous: CheckoutRequest | None

    @classmethod
    async def acquire(
        cls, service: CartService, key: str | None, data: PreviewRequest | Placement
    ) -> "Ticket":
        owner = service.owner.user_id
        # Same first lock as cart and profile mutations. The second concurrent
        # caller observes the first commit before checking for a retry.
        locked = await service.db.scalar(
            select(UserProfile.user_id).where(UserProfile.user_id == owner).with_for_update()
        )
        if locked is None:
            raise Denied(Code.NOT_FOUND)
        body = fingerprint(data)
        previous = None
        if key is not None:
            previous = await service.db.scalar(
                select(CheckoutRequest).where(
                    CheckoutRequest.user_id == owner, CheckoutRequest.key_digest == digest(key)
                )
            )
            if previous and not hmac.compare_digest(previous.request_digest, body):
                raise Denied(Code.IDEMPOTENCY_CONFLICT)
        return cls(service, key, body, previous.id if previous else uuid4(), previous)

    def issue(self, stage: str) -> str:
        if self.key is None:
            return secrets.token_urlsafe(32)
        # A fresh random request UUID and server key make this opaque. Exact
        # retries can recover the same credential without storing it in plaintext.
        secret = self.service.config.jwt_secret.get_secret_value().encode()
        key = hmac.digest(secret, b"twiggy-checkout/v1", "sha256")
        context = f"{stage}:{self.service.owner.user_id}:{self.nonce}:{self.key}".encode()
        return base64.urlsafe_b64encode(hmac.digest(key, context, "sha256")).rstrip(b"=").decode()

    def remember(self, outcome: str, confirmation_id: UUID) -> None:
        if self.key is not None:
            self.service.db.add(
                CheckoutRequest(
                    id=self.nonce,
                    user_id=self.service.owner.user_id,
                    key_digest=digest(self.key),
                    request_digest=self.request_digest,
                    outcome=outcome,
                    confirmation_id=confirmation_id,
                )
            )
