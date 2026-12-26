"""Checkpoint helpers. The HTTP host owns storage and the credential encryption key."""

import base64
import hmac
import re
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from pydantic import ValidationError

from app.agent.confirmation import Approval, Vault
from app.agent.state import Memory


def sanitize(text: str) -> str:
    # A pasted credential is never sent to a provider or stored in message history.
    if re.search(r"(?i)\bbearer\s+|[\w-]{40,}|(?:password|api[_ ]?key|secret|token)\s*[:=]", text):
        return "[credential removed]"
    return text


def cipher(secret: bytes, owner: UUID, conversation: UUID) -> Fernet:
    material = b"genie/approval/v1/" + owner.bytes + conversation.bytes
    return Fernet(base64.urlsafe_b64encode(hmac.digest(secret, material, "sha256")))


def restore(m: Memory, key: Fernet, blob: bytes | None) -> Vault:
    if blob:
        try:
            return Vault(Approval.model_validate_json(key.decrypt(blob)))
        except (InvalidToken, ValidationError):
            pass
    vault = Vault()
    vault.reset(m)
    return vault


def seal(vault: Vault, key: Fernet) -> bytes | None:
    if vault.approval:
        return key.encrypt(vault.approval.model_dump_json().encode())
    return None
