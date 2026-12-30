import asyncio
import ipaddress
import socket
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
    approval_seal_secret: SecretStr = SecretStr("")
    jwt_issuer: str = Field(default="twiggy-genie", min_length=1)
    jwt_audience: str = Field(default="twiggy-commerce", min_length=1)
    access_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    refresh_ttl_seconds: int = Field(default=604800, ge=3600, le=2592000)
    eval_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    auth_limit_per_minute: int = Field(default=10, gt=0)
    eval_limit_per_minute: int = Field(default=120, gt=0)
    confirmation_ttl_seconds: int = Field(default=300, ge=1, le=900)
    challenge_ttl_seconds: int = Field(default=90, ge=1, le=300)
    high_value_password_step_up: bool = False
    mcp_require_url_elicitation: bool = False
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
    genie_provider: Literal["groq", "gemini", "openrouter", "ollama", "nvidia"] = "groq"
    genie_fallback_providers: tuple[
        Literal["groq", "gemini", "openrouter", "ollama", "nvidia"], ...
    ] = ()
    genie_model: str = Field(default="", max_length=100, pattern=r"^[a-zA-Z0-9._:/-]*$")
    groq_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    openrouter_api_key: SecretStr = SecretStr("")
    ollama_base_url: str = Field(default="http://127.0.0.1:11434/v1", max_length=200)
    memory_embedding_provider: Literal["none", "pinecone", "nvidia"] = "none"
    pinecone_inference_url: str = Field(default="https://api.pinecone.io/embed", max_length=200)
    pinecone_embedding_model: str = Field(
        default="llama-text-embed-v2",
        max_length=100,
        pattern=r"^[a-zA-Z0-9._:/-]+$",
    )
    nvidia_api_key: SecretStr = SecretStr("")
    nvidia_base_url: str = Field(default="", max_length=200)
    nvidia_embedding_base_url: str = Field(
        default="https://integrate.api.nvidia.com/v1", max_length=200
    )
    nvidia_embedding_model: str = Field(
        default="nvidia/nemotron-3.5-embed-1b",
        max_length=100,
        pattern=r"^[a-zA-Z0-9._:/-]+$",
    )
    nvidia_embedding_dimensions: int = 1024
    nvidia_embedding_timeout_seconds: float = Field(default=4.0, ge=0.2, le=10.0)
    memory_embedding_dimensions: int | None = None
    memory_embedding_timeout_seconds: float | None = Field(default=None, ge=0.2, le=10.0)
    memory_owner_hash_secret: SecretStr = SecretStr("")
    memory_vector_store: Literal["none", "pinecone"] = "none"
    pinecone_api_key: SecretStr = SecretStr("")
    pinecone_index_host: str = Field(default="", max_length=200)
    pinecone_namespace: str = Field(
        default="twiggy-memory", max_length=64, pattern=r"^[A-Za-z0-9._-]{1,64}$"
    )
    pinecone_namespace_per_user: bool = False
    pinecone_api_version: str = Field(default="2025-10", pattern=r"^\d{4}-\d{2}$")
    pinecone_timeout_seconds: float = Field(default=3.0, ge=0.2, le=10.0)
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
    trusted_proxy_cidrs: tuple[str, ...] = ()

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
        _check_webhook_syntax(raw)
        return value

    @field_validator("memory_owner_hash_secret", "approval_seal_secret")
    @classmethod
    def check_optional_secret(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if raw and len(raw) < 32:
            raise ValueError("Optional secret must contain at least 32 characters")
        return value

    @field_validator(
        "memory_embedding_dimensions", "memory_embedding_timeout_seconds", mode="before"
    )
    @classmethod
    def blank_optional_number(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("nvidia_embedding_dimensions", "memory_embedding_dimensions")
    @classmethod
    def check_embedding_dimensions(cls, value: int | None) -> int | None:
        if value is not None and value not in (384, 512, 768, 1024, 2048):
            raise ValueError("Embedding dimensions must be 384, 512, 768, 1024, or 2048")
        return value

    @field_validator(
        "nvidia_base_url",
        "nvidia_embedding_base_url",
        "pinecone_index_host",
        "pinecone_inference_url",
    )
    @classmethod
    def check_memory_endpoint(cls, value: str) -> str:
        raw = value.strip().rstrip("/")
        if not raw:
            return ""
        _check_webhook_syntax(raw)
        parts = urlsplit(raw)
        if parts.query or parts.fragment:
            raise ValueError("Memory endpoint URL must not include query or fragment")
        return raw

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def check_trusted_proxies(cls, cidrs: tuple[str, ...]) -> tuple[str, ...]:
        for cidr in cidrs:
            ipaddress.ip_network(cidr, strict=False)
        return cidrs

    def model_post_init(self, __context: object) -> None:
        if (
            not self.postgres_url.get_secret_value().strip()
            and not self.postgres_password.get_secret_value().strip()
        ):
            raise ValueError("Set POSTGRES_URL or a nonempty POSTGRES_PASSWORD")
        if self.app_env == "production":
            if self.db_ssl_mode == "disable":
                raise ValueError("DB_SSL_MODE cannot be disable in production")
            if any(urlsplit(origin).scheme != "https" for origin in self.cors_origins):
                raise ValueError("CORS_ORIGINS must use https:// in production")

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
                or parts.password is not None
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
    def effective_embedding_dimensions(self) -> int:
        return (
            self.memory_embedding_dimensions
            if self.memory_embedding_dimensions is not None
            else self.nvidia_embedding_dimensions
        )

    @property
    def effective_embedding_timeout_seconds(self) -> float:
        return (
            self.memory_embedding_timeout_seconds
            if self.memory_embedding_timeout_seconds is not None
            else self.nvidia_embedding_timeout_seconds
        )

    @property
    def effective_approval_seal_secret(self) -> bytes:
        custom = self.approval_seal_secret.get_secret_value().strip()
        return (custom or self.jwt_secret.get_secret_value()).encode()

    @property
    def effective_memory_owner_secret(self) -> bytes:
        custom = self.memory_owner_hash_secret.get_secret_value().strip()
        return (custom or self.jwt_secret.get_secret_value()).encode()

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


def _is_public_ip(raw: str) -> bool:
    if "%" in raw:
        return False
    addr = ipaddress.ip_address(raw)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped.is_global
    return addr.is_global


def _check_webhook_syntax(raw: str) -> tuple[str, int]:
    parts = urlsplit(raw)
    host = (parts.hostname or "").rstrip(".").lower()
    if (
        parts.scheme != "https"
        or not host
        or parts.username is not None
        or parts.password is not None
    ):
        raise ValueError("Webhook URL must be an HTTPS URL without credentials")
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("Webhook URL must not target a local host")
    try:
        public = _is_public_ip(host)
    except ValueError:
        public = True
    if not public:
        raise ValueError("Webhook URL must not target a private or reserved IP address")
    return host, parts.port or 443


async def resolve_public_webhook(raw: str) -> tuple[str, int, str]:
    host, port = _check_webhook_syntax(raw)
    try:
        ipaddress.ip_address(host)
        return host, port, host
    except ValueError:
        pass
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos:
        raise ValueError("Webhook host did not resolve")
    pinned: str | None = None
    for info in infos:
        ip_str = info[4][0]
        if not isinstance(ip_str, str) or not _is_public_ip(ip_str):
            raise ValueError("Webhook host resolved to a non-public IP address")
        if pinned is None:
            pinned = ip_str
    assert pinned is not None
    return host, port, pinned


async def validate_public_webhook(raw: str) -> None:
    await resolve_public_webhook(raw)


def build_pinned_webhook_target(raw: str, host: str, port: int, pinned_ip: str) -> tuple[str, str]:
    parts = urlsplit(raw)
    ip_host = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip
    port_part = f":{port}" if port != 443 else ""
    path = parts.path or "/"
    query = f"?{parts.query}" if parts.query else ""
    host_display = f"[{host}]" if ":" in host else host
    return f"https://{ip_host}{port_part}{path}{query}", f"{host_display}{port_part}"
