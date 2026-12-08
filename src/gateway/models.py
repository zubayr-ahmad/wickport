from datetime import UTC, datetime
from uuid import uuid7

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, MetaData, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from gateway.security import KEY_PREFIX_LENGTH


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator):
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, _dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Timestamp must have a timezone")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, _dialect) -> datetime | None:
        return value.replace(tzinfo=UTC) if value is not None else None


class Base(DeclarativeBase):
    type_annotation_map = {datetime: UTCDateTime()}
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid7()))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class User(Base):
    __tablename__ = "users"

    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    is_active: Mapped[bool] = mapped_column(default=True)


class ApiKey(Base):
    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint("requests_per_minute > 0", name="positive_rate"),
        CheckConstraint("input_token_limit IS NULL OR input_token_limit >= 0", name="input_limit"),
        CheckConstraint(
            "output_token_limit IS NULL OR output_token_limit >= 0", name="output_limit"
        ),
        CheckConstraint("total_token_limit IS NULL OR total_token_limit >= 0", name="total_limit"),
    )

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    key_prefix: Mapped[str] = mapped_column(String(KEY_PREFIX_LENGTH))
    expires_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    requests_per_minute: Mapped[int] = mapped_column(default=10)
    input_token_limit: Mapped[int | None]
    output_token_limit: Mapped[int | None]
    total_token_limit: Mapped[int | None]


class Model(Base):
    __tablename__ = "models"
    __table_args__ = (
        CheckConstraint("max_context_tokens > 0", name="positive_context"),
        CheckConstraint("max_output_tokens > 0", name="positive_output"),
        CheckConstraint(
            "default_temperature >= 0 AND default_temperature <= 2", name="temperature"
        ),
    )

    alias: Mapped[str] = mapped_column(String(100), unique=True)
    ollama_tag: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(default=True)
    default_temperature: Mapped[float] = mapped_column(default=0.7)
    max_context_tokens: Mapped[int] = mapped_column(default=2048)
    max_output_tokens: Mapped[int] = mapped_column(default=512)
    default_context_tokens: Mapped[int] = mapped_column(default=2048)
    default_output_tokens: Mapped[int] = mapped_column(default=512)


class InferenceRequest(Base):
    __tablename__ = "inference_requests"
    __table_args__ = (
        Index("ix_requests_key_created", "api_key_id", "created_at"),
        CheckConstraint("status IN ('reserved','completed','failed','unknown')", name="status"),
        CheckConstraint("input_tokens IS NULL OR input_tokens >= 0", name="input_tokens"),
        CheckConstraint("output_tokens IS NULL OR output_tokens >= 0", name="output_tokens"),
        CheckConstraint("reserved_input_tokens >= 0", name="reserved_input"),
        CheckConstraint("reserved_output_tokens >= 0", name="reserved_output"),
    )

    api_key_id: Mapped[str] = mapped_column(ForeignKey("api_keys.id"))
    model_id: Mapped[str] = mapped_column(ForeignKey("models.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="reserved")
    http_status: Mapped[int | None]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    reserved_input_tokens: Mapped[int]
    reserved_output_tokens: Mapped[int]
    finished_at: Mapped[datetime | None]
    duration_ms: Mapped[int | None]
    error_code: Mapped[str | None] = mapped_column(String(64))
