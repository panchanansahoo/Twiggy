import pytest
from pydantic import ValidationError
from pydantic_settings import SettingsError

from app.core.config import Settings


@pytest.fixture(autouse=True)
def test_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "test-signing-key-only-for-unit-tests")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("POSTGRES_PORT", "0"),
        ("POSTGRES_PORT", "65536"),
        ("POSTGRES_HOST", "bad/path"),
        ("POSTGRES_DB", ""),
        ("POSTGRES_USER", " "),
        ("POSTGRES_PASSWORD", "   "),
        ("LOG_LEVEL", "QUIET"),
        ("JWT_SECRET", "too-short"),
        ("JWT_SECRET", " " * 40),
        ("CONFIRMATION_TTL_SECONDS", "0"),
        ("CHALLENGE_TTL_SECONDS", "301"),
        ("ORDER_PLACED_SECONDS", "0"),
        ("ORDER_ACCEPTED_SECONDS", "-1"),
        ("ORDER_PREPARING_SECONDS", "86401"),
        ("ORDER_OUT_FOR_DELIVERY_SECONDS", "0"),
        ("ORDER_WORKER_POLL_SECONDS", "0"),
        ("ORDER_EVENT_POLL_SECONDS", "0"),
        ("ORDER_HEARTBEAT_SECONDS", "0"),
        ("DELIVERY_FEE_PAISE", "-1"),
        ("TRAVEL_SPEED_KMH", "0"),
        ("TRAVEL_SPEED_KMH", "121"),
        ("AUTH_LIMIT_PER_MINUTE", "0"),
        ("JWT_ISSUER", ""),
        ("ACCESS_TTL_SECONDS", "-1"),
        ("APP_ENV", "unknown"),
        ("READINESS_TIMEOUT_SECONDS", "0"),
        ("READINESS_TIMEOUT_SECONDS", "31"),
        ("CORS_ORIGINS", "*"),
        ("CORS_ORIGINS", '["*"]'),
        ("CORS_ORIGINS", '["https://*.example.org"]'),
        ("CORS_ORIGINS", '["https://example.org/r"]'),
        ("CORS_ORIGINS", '["https://example.org:99999"]'),
        ("CORS_ORIGINS", '["file://example.org"]'),
        ("CORS_ORIGINS", '["https://user:pass@example.org"]'),
    ],
)
def test_invalid_config(monkeypatch: pytest.MonkeyPatch, key: str, value: str) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "sample")
    monkeypatch.setenv(key, value)
    with pytest.raises((ValidationError, SettingsError)):
        Settings(_env_file=None)


def test_password_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_environment_and_url(monkeypatch: pytest.MonkeyPatch) -> None:
    password = "test:@/%#"
    monkeypatch.setenv("POSTGRES_PASSWORD", password)
    monkeypatch.setenv("POSTGRES_PORT", "5454")
    monkeypatch.setenv("CORS_ORIGINS", '["https://app.example.org"]')
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ("https://app.example.org",)
    assert settings.database_url.port == 5454
    assert settings.database_url.password == password
    assert settings.database_url.drivername == "postgresql+asyncpg"
    assert password not in repr(settings)
    assert password not in str(settings.database_url)
