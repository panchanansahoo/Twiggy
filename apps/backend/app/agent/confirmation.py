"""Private checkout state. Neither the LLM nor the graph chooses a payment tool."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.agent.state import Memory
from app.agent.tool_executor import Failure


@dataclass(frozen=True)
class Incoming:
    owner: UUID
    conversation: UUID
    text: str
    reply_to: UUID | None
    input_mode: str = "text"
    language: str = "auto"

    @property
    def decision(self) -> str | None:
        if self.input_mode != "text":
            return None
        exact = self.text.strip().casefold().rstrip(".!।")
        if exact in {"हाँ", "हां", "haan", "হ্যাঁ", "জি হ্যাঁ"}:
            return "approve"
        if exact in {"नहीं", "nahi", "nahin", "না"}:
            return "decline"
        if re.fullmatch(
            r"yes|yes,? (?:please|confirm|place (?:the |my )?order)|"
            r"confirm(?: (?:the |my )?order)?|i confirm|approve",
            exact,
        ):
            return "approve"
        if re.fullmatch(
            r"no|no thanks|decline|reject|don't (?:order|place it)|cancel checkout", exact
        ):
            return "decline"
        return None


class Approval(BaseModel):
    owner: UUID
    conversation: UUID
    prompt: UUID
    expires: datetime
    confirmation_id: str = Field(repr=False)
    version: int
    total: int
    challenge_id: str | None = Field(default=None, repr=False)

    def authorize(self, msg: Incoming) -> dict[str, Any]:
        if self.owner != msg.owner or self.conversation != msg.conversation:
            raise Failure("ACTION_DENIED")
        if datetime.now(UTC) >= self.expires:
            raise Failure("CONFIRMATION_EXPIRED")
        if not msg.decision or (
            msg.reply_to != self.prompt and not (msg.decision == "decline" and msg.reply_to is None)
        ):
            raise Failure("APPROVAL_MISMATCH")
        args: dict[str, Any] = {
            "action": msg.decision,
            "confirmation_id": self.confirmation_id,
            "idempotency_key": f"decision:{self.prompt}",
        }
        if msg.decision == "approve" and self.challenge_id:
            if self.total <= 200_000:
                raise Failure("INVALID_CHALLENGE")
            args.update(challenge_id=self.challenge_id, approved_total_paise=self.total)
        return args


@dataclass
class Vault:
    approval: Approval | None = None

    def reset(self, m: Memory) -> None:
        self.approval = None
        m.pending_confirmation = None
        m.confirmation_expiry = None
        m.high_value_approval_state = "none"

    def remember(self, m: Memory, a: Approval) -> None:
        self.approval = a
        m.pending_confirmation = a.prompt
        m.confirmation_expiry = a.expires
        m.high_value_approval_state = "second" if a.challenge_id else "first"

    def consume(self, m: Memory) -> Approval:
        a = self.approval
        if (
            not a
            or a.prompt != m.pending_confirmation
            or m.pending_clarification
            or not m.cart_snapshot
            or m.cart_snapshot.version != a.version
            or m.cart_snapshot.total_paise != a.total
            or m.high_value_approval_state != ("second" if a.challenge_id else "first")
        ):
            raise Failure("APPROVAL_MISMATCH")
        self.reset(m)
        return a
