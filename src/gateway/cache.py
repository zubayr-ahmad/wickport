"""Read-through access checks; SQLite retains every admitted reservation."""

import logging
from datetime import date, datetime
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from gateway.config import Settings
from gateway.security import hash_key

logger = logging.getLogger(__name__)
AUTH_TTL = 30
BUDGET_TTL = 3600
REVISION_KEY = "gateway:access:revision"


class CachedKey(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    expires_at: datetime | None
    requests_per_minute: int
    input_token_limit: int | None
    output_token_limit: int | None
    total_token_limit: int | None
    revision: str = ""
    cache_id: str = Field(default_factory=lambda: uuid4().hex)


class BudgetSnapshot(BaseModel):
    day: date
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    recent_requests: list[float]


def create_cache(settings: Settings) -> AccessCache:
    client = (
        Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_connect_timeout=1,
            socket_timeout=1,
            max_connections=4,
            decode_responses=True,
            retry=Retry(NoBackoff(), 0),
        )
        if settings.redis_url
        else None
    )
    return AccessCache(client)


def invalidate_access_cache() -> None:
    """Called after administrator writes; the short auth TTL also bounds stale access."""
    cache = create_cache(Settings())
    try:
        cache.invalidate()
    finally:
        cache.close()


class AccessCache:
    def __init__(self, client: Redis | None) -> None:
        self.client = client
        # A process restart must rebuild usage from durable reservations, not old counters.
        self.run_id = uuid4().hex

    def close(self) -> None:
        if self.client is not None:
            self.client.close()

    def _failed(self) -> None:
        # A failed SET may leave counters behind a committed SQLite reservation.
        self.run_id = uuid4().hex
        logger.warning("access_cache_unavailable database_fallback=true")

    def invalidate(self) -> None:
        if self.client is not None:
            try:
                self.client.set(REVISION_KEY, uuid4().hex)
            except RedisError:
                self._failed()

    def get_key(self, raw_key: str) -> tuple[CachedKey | None, str]:
        if self.client is None:
            return None, ""
        try:
            revision, data = self.client.mget([REVISION_KEY, f"gateway:auth:{hash_key(raw_key)}"])
            if revision is None:
                self.client.set(REVISION_KEY, uuid4().hex, nx=True)
                revision = self.client.get(REVISION_KEY)
            key = CachedKey.model_validate_json(data) if data else None
            return (key if key and key.revision == revision else None), revision or ""
        except RedisError, ValidationError:
            self._failed()
            return None, ""

    def put_key(self, raw_key: str, key: CachedKey) -> None:
        if self.client is not None and key.revision:
            try:
                self.client.set(
                    f"gateway:auth:{hash_key(raw_key)}", key.model_dump_json(), ex=AUTH_TTL
                )
            except RedisError:
                self._failed()

    def _budget_key(self, key: CachedKey, day: date) -> str:
        return f"gateway:budget:{self.run_id}:{key.revision}:{key.cache_id}:{day}:{key.id}"

    def get_budget(self, key: CachedKey, day: date) -> BudgetSnapshot | None:
        if self.client is None or not key.revision:
            return None
        try:
            data = self.client.get(self._budget_key(key, day))
            value = BudgetSnapshot.model_validate_json(data) if data else None
            return value if value and value.day == day else None
        except RedisError, ValidationError:
            self._failed()
            return None

    def put_budget(self, key: CachedKey, value: BudgetSnapshot) -> None:
        if self.client is not None and key.revision:
            try:
                self.client.set(
                    self._budget_key(key, value.day), value.model_dump_json(), ex=BUDGET_TTL
                )
            except RedisError:
                self._failed()
