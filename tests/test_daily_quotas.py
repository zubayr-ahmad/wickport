from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from gateway.admin import change_key, usage
from gateway.cli import app
from gateway.errors import GatewayError
from gateway.models import ApiKey, InferenceRequest, Model, User
from gateway.quotas import quota_day_start
from gateway.repository import reserve
from gateway.schemas import ChatRequest


def test_quota_resets_at_utc_midnight_without_deleting_history(engine, credentials, monkeypatch):
    start = quota_day_start()
    change_key(engine, credentials[1], {"input_token_limit": 2048})
    body = ChatRequest(model="qwen2.5:3b", messages=[{"role": "user", "content": "hello"}])
    first = reserve(engine, credentials[2], body)
    with Session(engine) as session, session.begin():
        request = session.get(InferenceRequest, first.request_id)
        request.created_at = start + timedelta(hours=23)
        request.status = "unknown"
    with pytest.raises(GatewayError, match="Insufficient token budget"):
        reserve(engine, credentials[2], body)

    next_day = start + timedelta(days=1)
    monkeypatch.setattr("gateway.repository.utcnow", lambda: next_day)
    second = reserve(engine, credentials[2], body)
    assert len(usage(engine, credentials[1], 10, 0, today=False)) == 2
    with Session(engine) as session:
        assert session.get(InferenceRequest, first.request_id).status == "unknown"
        assert session.get(InferenceRequest, second.request_id).created_at == next_day


def test_admission_uses_same_utc_day_when_cache_lookup_crosses_midnight(
    engine, credentials, cache_client, monkeypatch
):
    client, _, _ = cache_client
    cache = client.app.state.cache
    lookup_budget = cache.get_budget
    next_day = quota_day_start() + timedelta(days=1)
    admitted_at = next_day - timedelta(milliseconds=1)
    now = admitted_at

    def cross_midnight(key, day):
        nonlocal now
        now = next_day
        return lookup_budget(key, day)

    monkeypatch.setattr("gateway.repository.utcnow", lambda: now)
    monkeypatch.setattr(cache, "get_budget", cross_midnight)
    body = ChatRequest(model="qwen2.5:3b", messages=[{"role": "user", "content": "hello"}])
    admission = reserve(engine, credentials[2], body, cache)

    with Session(engine) as session:
        assert session.get(InferenceRequest, admission.request_id).created_at == admitted_at
    key, _ = cache.get_key(credentials[2])
    assert key is not None
    previous_day_budget = lookup_budget(key, admitted_at.date())
    assert previous_day_budget.input_tokens == admission.context_tokens
    assert previous_day_budget.recent_requests == [admitted_at.timestamp()]
    assert lookup_budget(key, next_day.date()) is None


def test_today_report_excludes_previous_days(engine, credentials):
    first = reserve(
        engine,
        credentials[2],
        ChatRequest(model="qwen2.5:3b", messages=[{"role": "user", "content": "hello"}]),
    )
    with Session(engine) as session, session.begin():
        session.get(InferenceRequest, first.request_id).created_at = quota_day_start() - timedelta(
            seconds=1
        )
    assert usage(engine, credentials[1], 10, 0) == []
    assert len(usage(engine, credentials[1], 10, 0, today=False)) == 1


def test_onboarding_creates_user_and_default_daily_key(engine, settings, monkeypatch):
    monkeypatch.setenv("LOG_DIR", str(settings.log_dir))
    result = CliRunner().invoke(app, ["onboard"], input="Example user\nuser@example.com\n\n\n\n\n")
    assert result.exit_code == 0, result.output
    assert "10000000" in result.output
    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == "user@example.com"))
        key = session.scalar(select(ApiKey).where(ApiKey.user_id == user.id))
        assert key.name == "Default project"
        assert key.input_token_limit == key.output_token_limit == 10_000_000
        assert key.requests_per_minute == 10
    audit = "".join(path.read_text() for path in settings.log_dir.rglob("*.log"))
    assert "mg_" not in audit


def test_qwen_documented_limits_and_smaller_defaults(engine, credentials):
    with Session(engine) as session:
        model = session.scalar(select(Model).where(Model.alias == "qwen2.5:3b"))
        assert model.max_context_tokens == 32768
        assert model.max_output_tokens == 8192
        assert model.default_context_tokens == 2048
        assert model.default_output_tokens == 512
    admission = reserve(
        engine,
        credentials[2],
        ChatRequest(
            model="qwen2.5:3b",
            messages=[{"role": "user", "content": "hello"}],
            options={"num_ctx": 32768, "num_predict": 8192},
        ),
    )
    assert admission.context_tokens == 32768
    assert admission.output_tokens == 8192


@pytest.mark.parametrize(
    "options",
    [
        {"num_ctx": 32768, "num_predict": 8193},
        {"num_ctx": 1024, "num_predict": 2048},
    ],
)
def test_model_generation_must_fit_both_ceilings(engine, credentials, options):
    with pytest.raises(GatewayError) as error:
        reserve(
            engine,
            credentials[2],
            ChatRequest(
                model="qwen2.5:3b",
                messages=[{"role": "user", "content": "hello"}],
                options=options,
            ),
        )
    assert error.value.code == "model_limit_exceeded"
