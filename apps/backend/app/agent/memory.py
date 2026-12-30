"""Checkpoint helpers. The HTTP host owns storage and the credential encryption key."""

import base64
import hmac
import re
import unicodedata
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from pydantic import ValidationError

from app.agent.confirmation import Approval, Vault
from app.agent.state import Memory
from app.core.observability import logger

_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_SECRET = re.compile(
    r"(?i)\bbearer\s+"
    r"|\bbasic\s+[a-z0-9+/=]{16,}"
    r"|(?:password|passwd|pwd|api[-_ ]?key|secret|token|authorization|cookie)\s*[:=]"
    r"|(?-i:AIza)[0-9A-Za-z_-]{35}"
    r"|\bsk-(?:or-|proj-|ant-)?[0-9A-Za-z_-]{20,}"
    r"|\bgsk_[0-9A-Za-z_-]{20,}"
    r"|\b(?-i:eyJ)[0-9A-Za-z_-]+\.[0-9A-Za-z_-]+\.[0-9A-Za-z_-]+"
    r"|postgres(?:ql)?://\S+:\S+@"
    r"|[\w-]{40,}"
)


def sanitize(text: str) -> str:
    # A pasted credential is never sent to a provider or stored in message history.
    normalized = _ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", text))
    if _SECRET.search(normalized):
        return "[credential removed]"
    return _CONTROLS.sub("", text)


def cipher(secret: bytes, owner: UUID, conversation: UUID) -> Fernet:
    material = b"genie/approval/v1/" + owner.bytes + conversation.bytes
    return Fernet(base64.urlsafe_b64encode(hmac.digest(secret, material, "sha256")))


def restore(m: Memory, key: Fernet, blob: bytes | None, *, ttl: int | None = None) -> Vault:
    if blob:
        reason: str | None = None
        try:
            plaintext = key.decrypt(blob) if ttl is None else key.decrypt(blob, ttl=ttl)
            approval = Approval.model_validate_json(plaintext)
            if (
                approval.owner == m.authenticated_user
                and approval.conversation == m.conversation_id
            ):
                return Vault(approval)
            reason = "SCOPE_MISMATCH"
        except InvalidToken:
            reason = "INVALID_TOKEN"
        except ValidationError:
            reason = "VALIDATION_ERROR"
        if reason is not None:
            logger.warning("genie.approval_restore_failed", extra={"outcome_code": reason})
    vault = Vault()
    vault.reset(m)
    return vault


def seal(vault: Vault, key: Fernet) -> bytes | None:
    if vault.approval:
        return key.encrypt(vault.approval.model_dump_json().encode())
    return None
