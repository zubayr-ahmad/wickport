from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from gateway.admin import change_key, usage
from gateway.errors import GatewayError
from gateway.models import InferenceRequest
from gateway.repository import reserve
from gateway.schemas import ChatRequest


def test_quota_resets_at_utc_midnight_without_deleting_history(engine, credentials, monkeypatch):
    before_midnight = datetime(2026, 1, 1, 23, 59, tzinfo=UTC)
    monkeypatch.setattr("gateway.repository.utcnow", lambda: before_midnight)
    change_key(engine, credentials[1], {"input_token_limit": 2048})
    body = ChatRequest(model="test-model", messages=[{"role": "user", "content": "hello"}])
    first = reserve(engine, credentials[2], body)
    with Session(engine) as session, session.begin():
        request = session.get(InferenceRequest, first.request_id)
        request.status = "unknown"
    with pytest.raises(GatewayError, match="Insufficient token budget"):
        reserve(engine, credentials[2], body)

    next_day = before_midnight + timedelta(minutes=1)
    monkeypatch.setattr("gateway.repository.utcnow", lambda: next_day)
    second = reserve(engine, credentials[2], body)
    assert len(usage(engine, credentials[1], 10, 0, today=False)) == 2
    with Session(engine) as session:
        assert session.get(InferenceRequest, first.request_id).status == "unknown"
        assert session.get(InferenceRequest, second.request_id).created_at == next_day
