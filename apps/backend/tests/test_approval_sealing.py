"""Unit tests for Fernet approval sealing secret separation, TTL, scope, and logging."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from app.agent.confirmation import Approval, Vault
from app.agent.memory import cipher, restore, seal
from app.agent.state import Memory
from app.core.config import Settings
from app.core.observability import logger


def _settings(**overrides: object) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        order_worker_enabled=False,
        postgres_password=SecretStr("test-only"),
        jwt_secret=SecretStr("j" * 40),
        **overrides,  # type: ignore[arg-type]
    )


def _memory_and_approval() -> tuple[Memory, Approval]:
    owner, conv, prompt = uuid4(), uuid4(), uuid4()
    mem = Memory(
        authenticated_user=owner,
        conversation_id=conv,
        pending_confirmation=prompt,
        high_value_approval_state="first",
    )
    approval = Approval(
        owner=owner,
        conversation=conv,
        prompt=prompt,
        expires=datetime.now(UTC) + timedelta(minutes=5),
        confirmation_id="cid-secret-value",
        version=1,
        total=200100,
        challenge_id="ch-secret-value",
    )
    return mem, approval


def test_effective_approval_seal_secret_fallback_and_validation() -> None:
    default = _settings()
    assert default.effective_approval_seal_secret == b"j" * 40
    custom = _settings(approval_seal_secret=SecretStr("s" * 40))
    assert custom.effective_approval_seal_secret == b"s" * 40
    with pytest.raises(ValidationError):
        _settings(approval_seal_secret=SecretStr("too-short"))


def test_restore_valid_and_rejects_expired_ttl_with_sanitized_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mem, approval = _memory_and_approval()
    key = cipher(b"s" * 40, mem.authenticated_user, mem.conversation_id)
    now = int(time.time())
    blob = key.encrypt_at_time(approval.model_dump_json().encode(), current_time=now - 120)
    assert blob is not None
    assert b"cid-secret-value" not in blob and b"ch-secret-value" not in blob

    # Succeeds without tight TTL.
    restored = restore(mem, key, blob, ttl=300)
    assert restored.approval == approval

    # Fails closed when ciphertext exceeds Fernet TTL and emits sanitized log.
    records: list[logging.LogRecord] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    capture = _Capture()
    logger.addHandler(capture)
    try:
        stale = restore(mem, key, blob, ttl=60)
    finally:
        logger.removeHandler(capture)
    assert stale.approval is None
    assert mem.pending_confirmation is None
    assert mem.high_value_approval_state == "none"
    assert any(
        r.getMessage() == "genie.approval_restore_failed"
        and getattr(r, "outcome_code", None) == "INVALID_TOKEN"
        and "cid-secret-value" not in r.getMessage()
        and "ch-secret-value" not in r.getMessage()
        for r in records
    )


def test_restore_rejects_scope_mismatch_even_with_valid_key() -> None:
    mem, approval = _memory_and_approval()
    key = cipher(b"s" * 40, mem.authenticated_user, mem.conversation_id)
    wrong_owner = approval.model_copy(update={"owner": uuid4()})
    blob = seal(Vault(wrong_owner), key)
    records: list[logging.LogRecord] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    capture = _Capture()
    logger.addHandler(capture)
    try:
        restored = restore(mem, key, blob, ttl=300)
    finally:
        logger.removeHandler(capture)
    assert restored.approval is None
    assert mem.pending_confirmation is None
    assert any(
        r.getMessage() == "genie.approval_restore_failed"
        and getattr(r, "outcome_code", None) == "SCOPE_MISMATCH"
        for r in records
    )
