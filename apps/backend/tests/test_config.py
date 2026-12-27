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
        ("EVAL_CLEANUP_RETENTION_SECONDS", "59"),
        ("EVAL_CLEANUP_INTERVAL_SECONDS", "0"),
        ("ORDER_EVENT_POLL_SECONDS", "0"),
        ("ORDER_HEARTBEAT_SECONDS", "0"),
        ("DELIVERY_FEE_PAISE", "-1"),
        ("TRAVEL_SPEED_KMH", "0"),
        ("TRAVEL_SPEED_KMH", "121"),
        ("TRAVEL_ROAD_FACTOR", "0.9"),
        ("TRAVEL_ROAD_FACTOR", "3.1"),
        ("TRAVEL_BUFFER_MINUTES", "-1"),
        ("TRAVEL_BUFFER_MINUTES", "61"),
        ("EMAIL_WEBHOOK_URL", "http://insecure.example/mail"),
        ("EMAIL_WEBHOOK_URL", "https://[::1]/mail"),
        ("EMAIL_VERIFY_TTL_SECONDS", "59"),
        ("PASSWORD_RESET_TTL_SECONDS", "86401"),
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
        ("CORS_ORIGINS", '["https://:pass@example.org"]'),
        ("DB_POOL_SIZE", "0"),
        ("DB_MAX_OVERFLOW", "-1"),
        ("DB_SSL_MODE", "invalid"),
        ("POSTGRES_URL", "http://not-postgres.example"),
        ("ERROR_WEBHOOK_URL", "http://insecure.example/hook"),
        ("ERROR_WEBHOOK_URL", "https://user:pass@hook.example/hook"),
        ("ERROR_WEBHOOK_URL", "https://:pass@hook.example/hook"),
        ("ERROR_WEBHOOK_URL", "https://localhost/hook"),
        ("ERROR_WEBHOOK_URL", "https://localhost./hook"),
        ("ERROR_WEBHOOK_URL", "https://127.0.0.1/hook"),
        ("ERROR_WEBHOOK_URL", "https://[::ffff:127.0.0.1]/hook"),
        ("ERROR_WEBHOOK_URL", "https://169.254.169.254/latest/meta-data"),
        ("ERROR_WEBHOOK_URL", "https://10.0.0.1/hook"),
        ("TRUSTED_PROXY_CIDRS", '["not-a-cidr"]'),
    ],
)
def test_invalid_config(monkeypatch: pytest.MonkeyPatch, key: str, value: str) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "sample")
    monkeypatch.setenv(key, value)
    with pytest.raises((ValidationError, SettingsError)):
        Settings(_env_file=None)


def test_password_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_managed_postgres_url_and_pooling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.setenv("POSTGRES_URL", "postgresql://user:secretpw@db.example.com:6543/twiggy")
    monkeypatch.setenv("DB_SSL_MODE", "require")
    monkeypatch.setenv("DB_POOL_SIZE", "5")
    settings = Settings(_env_file=None)
    assert settings.database_url.drivername == "postgresql+asyncpg"
    assert settings.database_url.host == "db.example.com"
    assert settings.database_url.port == 6543
    assert settings.db_ssl_mode == "require"
    assert settings.db_pool_size == 5
    assert "secretpw" not in str(settings.database_url)


def test_port_env_sets_loopback_mcp_port(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import create_app

    monkeypatch.setenv("POSTGRES_PASSWORD", "sample")
    monkeypatch.delenv("GENIE_MCP_PORT", raising=False)
    monkeypatch.setenv("PORT", "10000")
    app = create_app(Settings(_env_file=None))
    assert app.state.genie_mcp_port == 10000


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


def test_production_guards_and_trusted_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "sample")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DB_SSL_MODE", "disable")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    monkeypatch.setenv("DB_SSL_MODE", "require")
    monkeypatch.setenv("CORS_ORIGINS", '["http://app.example.org"]')
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    monkeypatch.setenv("CORS_ORIGINS", '["https://app.example.org"]')
    monkeypatch.setenv("TRUSTED_PROXY_CIDRS", '["10.0.0.0/8"]')
    cfg = Settings(_env_file=None)
    assert cfg.trusted_proxy_cidrs == ("10.0.0.0/8",)


async def test_validate_public_webhook_blocks_private_dns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    import socket

    from app.core.config import validate_public_webhook

    loop = asyncio.get_running_loop()

    async def fake_private(
        host: str, port: int, *, type: int = 0
    ) -> list[tuple[socket.AddressFamily, socket.SocketKind, int, str, tuple[str, int]]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(loop, "getaddrinfo", fake_private)
    with pytest.raises(ValueError):
        await validate_public_webhook("https://127.0.0.1.nip.io/hook")

    async def fake_public(
        host: str, port: int, *, type: int = 0
    ) -> list[tuple[socket.AddressFamily, socket.SocketKind, int, str, tuple[str, int]]]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(loop, "getaddrinfo", fake_public)
    await validate_public_webhook("https://hooks.example.org/hook")

    from app.core.config import build_pinned_webhook_target, resolve_public_webhook

    host, port, pinned = await resolve_public_webhook("https://hooks.example.org:8443/hook?x=1")
    assert (host, port, pinned) == ("hooks.example.org", 8443, "93.184.216.34")
    target_url, host_header = build_pinned_webhook_target(
        "https://hooks.example.org:8443/hook?x=1", host, port, pinned
    )
    assert target_url == "https://93.184.216.34:8443/hook?x=1"
    assert host_header == "hooks.example.org:8443"
    v6_url, v6_host = build_pinned_webhook_target(
        "https://hooks.example.org/hook", "hooks.example.org", 443, "2001:db8::1"
    )
    assert v6_url == "https://[2001:db8::1]/hook"
    assert v6_host == "hooks.example.org"
