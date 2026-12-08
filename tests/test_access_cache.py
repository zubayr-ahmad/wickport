from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from redis.exceptions import ConnectionError
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from gateway.admin import change_key, change_user
from gateway.cache import AccessCache, BudgetSnapshot
from gateway.errors import GatewayError
from gateway.models import InferenceRequest, utcnow
from gateway.quotas import quota_day_start
from gateway.repository import authenticate, reconcile, reserve
from gateway.schemas import ChatRequest, RequestStatus, UsageEvent


def headers(credentials):
    return {"Authorization": f"Bearer {credentials[2]}"}


def body():
    return ChatRequest(
        model="qwen2.5:3b", messages=[{"role": "user", "content": "hello"}], stream=False
    )


def test_warm_request_skips_key_lookup_and_usage_queries(cache_client, credentials, engine):
    client, redis, _ = cache_client
    assert (
        client.post("/api/chat", headers=headers(credentials), json=body().model_dump()).status_code
        == 200
    )
    client.app.state.usage.flush()
    statements = []

    def capture(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement.lower())

    runtime_engine = client.app.state.engine
    event.listen(runtime_engine, "before_cursor_execute", capture)
    try:
        response = client.post("/api/chat", headers=headers(credentials), json=body().model_dump())
    finally:
        event.remove(runtime_engine, "before_cursor_execute", capture)
    assert response.status_code == 200
    assert response.json()["message"]["content"] == "Hello world"
    selects = [value for value in statements if value.lstrip().startswith("select")]
    assert selects
    assert all("api_keys" not in value and "inference_requests" not in value for value in selects)
    assert redis.keys("gateway:auth:*")
    assert redis.keys("gateway:budget:*")
    assert not redis.keys("gateway:session:*")


@pytest.mark.parametrize("action", ["revoke", "disable_user", "lower_limit"])
def test_management_changes_invalidate_cached_access(cache_client, credentials, engine, action):
    client, _, _ = cache_client
    assert client.get("/api/tags", headers=headers(credentials)).status_code == 200
    if action == "revoke":
        change_key(engine, credentials[1], {"revoked_at": utcnow()})
    elif action == "disable_user":
        change_user(engine, credentials[0], False)
    else:
        change_key(engine, credentials[1], {"input_token_limit": 0})
    response = client.post("/api/chat", headers=headers(credentials), json=body().model_dump())
    assert response.status_code == (429 if action == "lower_limit" else 401)


def test_cached_key_cannot_outlive_its_expiry(cache_client, credentials, engine, monkeypatch):
    client, _, _ = cache_client
    now = utcnow()
    change_key(engine, credentials[1], {"expires_at": now + timedelta(seconds=10)})
    assert client.get("/api/tags", headers=headers(credentials)).status_code == 200
    monkeypatch.setattr("gateway.repository.utcnow", lambda: now + timedelta(seconds=11))
    assert client.get("/api/tags", headers=headers(credentials)).status_code == 401


def test_cache_eviction_and_process_restart_preserve_reserved_budget(
    cache_client, credentials, engine
):
    client, redis, _ = cache_client
    cache = client.app.state.cache
    change_key(engine, credentials[1], {"input_token_limit": 2048})
    reserve(engine, credentials[2], body(), cache)
    redis.delete(*redis.keys("gateway:budget:*"))
    with pytest.raises(GatewayError, match="budget"):
        reserve(engine, credentials[2], body(), cache)
    with pytest.raises(GatewayError, match="budget"):
        reserve(engine, credentials[2], body(), AccessCache(redis))
    redis.flushdb()
    with pytest.raises(GatewayError, match="budget"):
        reserve(engine, credentials[2], body(), cache)


def test_cached_concurrent_reservations_cannot_overspend(cache_client, credentials, engine):
    client, _, _ = cache_client
    change_key(engine, credentials[1], {"input_token_limit": 2048})

    def attempt(_index):
        try:
            reserve(engine, credentials[2], body(), client.app.state.cache)
            return "accepted"
        except GatewayError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert sorted(results) == ["accepted", "quota_exceeded"]


def test_reconciled_usage_frees_conservative_cached_reservations(cache_client, credentials, engine):
    client, _, _ = cache_client
    cache = client.app.state.cache
    change_key(engine, credentials[1], {"input_token_limit": 3000})
    first = reserve(engine, credentials[2], body(), cache)
    reconcile(
        engine,
        [
            UsageEvent(
                request_id=first.request_id,
                status=RequestStatus.COMPLETED,
                http_status=200,
                input_tokens=20,
                output_tokens=5,
                finished_at=utcnow(),
                duration_ms=1,
            )
        ],
    )
    second = reserve(engine, credentials[2], body(), cache)
    assert second.request_id != first.request_id
    with Session(engine) as session:
        key = authenticate(session, credentials[2], cache)
    assert cache.get_budget(key, quota_day_start().date()).input_tokens == 2068


def test_cache_write_failure_cannot_leave_usable_stale_counters(
    cache_client, credentials, engine, monkeypatch
):
    client, redis, _ = cache_client
    cache = client.app.state.cache
    change_key(engine, credentials[1], {"input_token_limit": 2048})
    with Session(engine) as session:
        key = authenticate(session, credentials[2], cache)
    cache.put_budget(
        key,
        BudgetSnapshot(
            day=quota_day_start().date(), input_tokens=0, output_tokens=0, recent_requests=[]
        ),
    )
    original_set = redis.set

    def failing_set(name, *args, **kwargs):
        if name.startswith("gateway:budget:"):
            raise ConnectionError("Injected lost write")
        return original_set(name, *args, **kwargs)

    previous_run = cache.run_id
    monkeypatch.setattr(redis, "set", failing_set)
    reserve(engine, credentials[2], body(), cache)
    assert cache.run_id != previous_run
    monkeypatch.setattr(redis, "set", original_set)
    with pytest.raises(GatewayError, match="budget"):
        reserve(engine, credentials[2], body(), cache)


def test_redis_failure_falls_back_to_durable_checks(cache_client, credentials, engine):
    client, _, server = cache_client
    change_key(engine, credentials[1], {"input_token_limit": 0})
    server.connected = False
    response = client.post("/api/chat", headers=headers(credentials), json=body().model_dump())
    assert response.status_code == 429
    assert response.json()["code"] == "quota_exceeded"


def test_daily_cache_does_not_carry_yesterdays_allowance(
    cache_client, credentials, engine, monkeypatch
):
    client, _, _ = cache_client
    change_key(engine, credentials[1], {"input_token_limit": 2048})
    first = reserve(engine, credentials[2], body(), client.app.state.cache)
    now = utcnow()
    monkeypatch.setattr("gateway.repository.utcnow", lambda: now + timedelta(days=1))
    second = reserve(engine, credentials[2], body(), client.app.state.cache)
    assert second.request_id != first.request_id


def test_response_does_not_wait_for_usage_reconciliation(
    cache_client, credentials, engine, monkeypatch
):
    client, _, _ = cache_client
    worker = client.app.state.usage
    flush = worker.flush
    monkeypatch.setattr(worker, "flush", lambda: 0)
    response = client.post("/api/chat", headers=headers(credentials), json=body().model_dump())
    assert response.status_code == 200
    with Session(engine) as session:
        record = session.scalar(select(InferenceRequest))
        assert record.status == "reserved"
        assert record.input_tokens is None
    monkeypatch.setattr(worker, "flush", flush)
    worker.flush()
    with Session(engine) as session:
        record = session.scalar(select(InferenceRequest))
        assert record.status == "completed"
        assert record.input_tokens == 20
