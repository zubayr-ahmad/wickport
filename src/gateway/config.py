from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///data/gateway.db"
    ollama_url: str = "http://127.0.0.1:11434"
    data_dir: Path = Path("data")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_timeout: float = Field(default=5, gt=0, le=30)
    upstream_timeout: float = Field(default=180, gt=0)
    max_waiting_requests: int = Field(default=4, ge=0, le=100)
    queue_wait_timeout: float = Field(default=30, gt=0)
    max_body_bytes: int = Field(default=262_144, gt=0)
    max_pending_usage: int = Field(default=10_000, gt=0)
    wickport_ui_enabled: bool = False
    wickport_operator_email: str = ""
    wickport_operator_password: SecretStr = SecretStr("")
    wickport_ui_directory: Path = Path("web/dist")
    wickport_ui_secure_cookie: bool = True

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        try:
            url = make_url(value)
        except ArgumentError as error:
            raise ValueError("DATABASE_URL must be a SQLite file URL") from error
        if (
            url.drivername != "sqlite"
            or not url.database
            or url.database == ":memory:"
            or url.query
        ):
            raise ValueError("DATABASE_URL must point to a local SQLite file")
        return value

    @field_validator("ollama_url")
    @classmethod
    def validate_ollama_url(cls, value: str) -> str:
        endpoint = value.rstrip("/")
        parsed = urlsplit(endpoint)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("OLLAMA_URL must be an HTTP(S) URL without credentials or parameters")
        return endpoint
