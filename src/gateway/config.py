from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
COMPOSE_OLLAMA_URL = "http://ollama:11434"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///data/gateway.db"
    ollama_url: str = "http://127.0.0.1:11434"
    redis_url: SecretStr | None = None
    data_dir: Path = Path("data")
    log_dir: Path = Path("logs")
    log_level: str = "INFO"
    database_timeout: float = Field(default=5, gt=0, le=30)
    upstream_timeout: float = Field(default=180, gt=0)
    max_waiting_requests: int = Field(default=4, ge=0, le=100)
    queue_wait_timeout: float = Field(default=30, gt=0)
    max_body_bytes: int = Field(default=262_144, gt=0)
    max_pending_usage: int = Field(default=10_000, gt=0)

    @field_validator("redis_url", mode="before")
    @classmethod
    def validate_redis_url(cls, value: str | SecretStr | None) -> str | SecretStr | None:
        if value is None or value == "":
            return None
        parsed = urlsplit(value.get_secret_value() if isinstance(value, SecretStr) else value)
        if parsed.scheme != "redis" or parsed.hostname not in LOOPBACK_HOSTS:
            raise ValueError("Redis must use a local loopback endpoint")
        return value

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value.startswith("sqlite:///"):
            raise ValueError("DATABASE_URL must point to a local SQLite file")
        if value.endswith("\\"):
            raise ValueError("DATABASE_URL must not end with a backslash")
        return value

    @field_validator("ollama_url")
    @classmethod
    def validate_ollama_url(cls, value: str) -> str:
        endpoint = value.rstrip("/")
        if endpoint == COMPOSE_OLLAMA_URL:
            return endpoint
        parsed = urlsplit(endpoint)
        if parsed.scheme != "http" or parsed.hostname not in LOOPBACK_HOSTS:
            raise ValueError("Ollama must use a loopback HTTP endpoint or the Compose service URL")
        return endpoint
