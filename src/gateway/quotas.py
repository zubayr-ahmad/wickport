from datetime import UTC, datetime

from gateway.models import utcnow

DEFAULT_DAILY_TOKENS = 10_000_000


def quota_day_start(timestamp: datetime | None = None) -> datetime:
    """Use UTC calendar days without a reset job or mutable counters."""
    timestamp = utcnow() if timestamp is None else timestamp.astimezone(UTC)
    return timestamp.replace(hour=0, minute=0, second=0, microsecond=0)
