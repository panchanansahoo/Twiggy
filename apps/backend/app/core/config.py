from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[4] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
        frozen=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    postgres_host: str = Field(default="127.0.0.1", pattern=r"^[A-Za-z0-9._:-]+$")
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = Field(default="twiggy", pattern=r"^[A-Za-z0-9_-]+$")
    postgres_user: str = Field(default="twiggy", pattern=r"^[A-Za-z0-9_-]+$")
    postgres_password: SecretStr = SecretStr("")
    postgres_url: SecretStr = SecretStr("")
    db_pool_size: int = Field(default=10, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=50)
    db_pool_timeout_seconds: float = Field(default=30, gt=0, le=120)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60, le=7200)
    db_pool_pre_ping: bool = False
    db_ssl_mode: Literal["disable", "prefer", "require", "verify-ca", "verify-full"] = "prefer"
    error_webhook_url: SecretStr = SecretStr("")
    email_webhook_url: SecretStr = SecretStr("")
    email_verify_ttl_seconds: int = Field(default=86400, ge=60, le=604800)
    password_reset_ttl_seconds: int = Field(default=1800, ge=60, le=86400)
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_issuer: str = Field(default="twiggy-genie", min_length=1)
    jwt_audience: str = Field(default="twiggy-commerce", min_length=1)
    access_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    refresh_ttl_seconds: int = Field(default=604800, ge=3600, le=2592000)
    eval_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    auth_limit_per_minute: int = Field(default=10, gt=0)
    eval_limit_per_minute: int = Field(default=120, gt=0)
    confirmation_ttl_seconds: int = Field(default=300, ge=1, le=900)
    challenge_ttl_seconds: int = Field(default=90, ge=1, le=300)
    order_worker_enabled: bool = True
    eval_cleanup_enabled: bool = True
    eval_cleanup_retention_seconds: int = Field(default=86400, ge=60, le=2592000)
    eval_cleanup_interval_seconds: float = Field(default=3600, ge=1, le=86400)
    order_placed_seconds: int = Field(default=15, ge=1, le=86400)
    order_accepted_seconds: int = Field(default=30, ge=1, le=86400)
    order_preparing_seconds: int = Field(default=45, ge=1, le=86400)
    order_out_for_delivery_seconds: int = Field(default=30, ge=1, le=86400)
    order_worker_poll_seconds: float = Field(default=1, ge=0.05, le=60)
    order_event_poll_seconds: float = Field(default=1, ge=0.05, le=60)
    order_heartbeat_seconds: float = Field(default=15, ge=0.1, le=60)
    delivery_fee_paise: int = Field(default=0, ge=0, le=9223372036854775807)
    travel_speed_kmh: int = Field(default=20, ge=1, le=120)
    travel_road_factor: float = Field(default=1.0, ge=1.0, le=3.0)
    travel_buffer_minutes: int = Field(default=0, ge=0, le=60)
    genie_provider: Literal["groq", "gemini", "openrouter", "ollama"] = "groq"
    genie_fallback_providers: tuple[Literal["groq", "gemini", "openrouter", "ollama"], ...] = ()
    genie_model: str = Field(default="", max_length=100, pattern=r"^[a-zA-Z0-9._:/-]*$")
    groq_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    openrouter_api_key: SecretStr = SecretStr("")
    ollama_base_url: str = Field(default="http://127.0.0.1:11434/v1", max_length=200)
    genie_tool_limit: int = Field(default=6, ge=1, le=12)
    genie_timeout_seconds: float = Field(default=8, ge=0.1, le=20)
    genie_mcp_port: int = Field(default=8000, ge=1, le=65535)
    chat_limit_per_minute: int = Field(default=120, gt=0)
    api_limit_per_minute: int = Field(default=300, gt=0)
    mcp_allowed_hosts: tuple[str, ...] = (
        "localhost",
        "127.0.0.1",
        "localhost:*",
        "127.0.0.1:*",
        "[::1]:*",
    )
    readiness_timeout_seconds: float = Field(default=3, gt=0, le=30)
    cors_origins: tuple[str, ...] = ()

    @field_validator("jwt_secret")
    @classmethod
    def valid_key(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().strip()) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 characters")
        return value

    @field_validator("postgres_password")
    @classmethod
    def password_required(cls, value: SecretStr) -> SecretStr:
        if value.get_secret_value() != "" and not value.get_secret_value().strip():
            raise ValueError("Set a nonempty POSTGRES_PASSWORD")
        return value

    @field_validator("postgres_url")
    @classmethod
    def check_database_url(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not raw:
            return value
        parts = urlsplit(raw)
        if (
            parts.scheme not in ("postgresql", "postgres", "postgresql+asyncpg")
            or not parts.hostname
        ):
            raise ValueError("POSTGRES_URL must be a valid postgresql:// connection string")
        return value

    @field_validator("error_webhook_url", "email_webhook_url")
    @classmethod
    def check_webhook(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not raw:
            return value
        parts = urlsplit(raw)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None:
            raise ValueError("Webhook URL must be an HTTPS URL without credentials")
        return value

    def model_post_init(self, __context: object) -> None:
        if (
            not self.postgres_url.get_secret_value().strip()
            and not self.postgres_password.get_secret_value().strip()
        ):
            raise ValueError("Set POSTGRES_URL or a nonempty POSTGRES_PASSWORD")

    @field_validator("ollama_base_url")
    @classmethod
    def check_ollama_url(cls, value: str) -> str:
        raw = value.strip().rstrip("/")
        parts = urlsplit(raw)
        if (
            parts.scheme not in ("http", "https")
            or parts.hostname not in ("127.0.0.1", "localhost", "::1")
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
        ):
            raise ValueError("OLLAMA_BASE_URL must be a loopback HTTP(S) URL without credentials")
        return raw

    @field_validator("cors_origins")
    @classmethod
    def check_origins(cls, origins: tuple[str, ...]) -> tuple[str, ...]:
        for origin in origins:
            parts = urlsplit(origin)
            if (
                parts.scheme not in ("http", "https")
                or not parts.hostname
                or parts.username is not None
                or any(c.isspace() or c in "*\\%" for c in origin)
                or parts.port == 0
                or parts.netloc.endswith(":")
                or origin != f"{parts.scheme}://{parts.netloc}"
            ):
                raise ValueError(
                    "Use an exact HTTP(S) origin with no credentials, path or wildcard"
                )
        return origins

    @property
    def database_url(self) -> URL:
        raw = self.postgres_url.get_secret_value().strip()
        if raw:
            parsed = make_url(raw)
            if parsed.drivername in ("postgres", "postgresql"):
                parsed = parsed.set(drivername="postgresql+asyncpg")
            return parsed
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
