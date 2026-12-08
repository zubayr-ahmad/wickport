import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from gateway.admin import change_key, change_user
from gateway.errors import GatewayError
from gateway.models import InferenceRequest, utcnow
from gateway.repository import reserve
from gateway.schemas import ChatRequest


def chat_body(content="hello", stream=False):
    return {
        "model": "test-model",
        "messages": [{"role": "user", "content": content}],
        "stream": stream,
    }


def authorization(credentials):
    return {"Authorization": f"Bearer {credentials[2]}"}


def test_requires_bearer_key(client):
    response = client.post("/api/chat", json=chat_body())
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("state", ["revoked", "expired", "disabled_user"])
def test_inactive_credentials_are_rejected(client, engine, credentials, state):
    if state == "disabled_user":
        change_user(engine, credentials[0], False)
    else:
        field = "revoked_at" if state == "revoked" else "expires_at"
        change_key(engine, credentials[1], {field: utcnow() - timedelta(seconds=1)})
    response = client.post("/api/chat", json=chat_body(), headers=authorization(credentials))
    assert response.status_code == 401


def test_streams_alias_and_persists_separate_counts(client, credentials, engine, ollama_server):
    response = client.post(
        "/api/chat", json=chat_body(stream=True), headers=authorization(credentials)
    )
    assert response.status_code == 200
    chunks = [json.loads(line) for line in response.text.splitlines()]
    assert chunks[0]["message"]["content"] == "Hello"
    assert chunks[-1]["model"] == "test-model"
    assert chunks[-1]["done"] is True
    forwarded = ollama_server.requests[0]
    assert forwarded["model"] == "example:latest"
    assert "keep_alive" not in forwarded
    assert "num_thread" not in forwarded["options"]
    client.app.state.usage.flush()
    with Session(engine) as session:
        request = session.get(InferenceRequest, response.headers["x-request-id"])
        assert request.input_tokens == 20
        assert request.output_tokens == 5
        assert request.status == "completed"


def test_nonstream_combines_content(client, credentials):
    response = client.post("/api/chat", json=chat_body(), headers=authorization(credentials))
    assert response.status_code == 200
    assert response.json()["message"]["content"] == "Hello world"
    assert response.json()["eval_count"] == 5


def test_context_limit_checked_before_upstream(client, credentials, ollama_server):
    body = chat_body()
    body["options"] = {"num_ctx": 4097}
    response = client.post("/api/chat", json=body, headers=authorization(credentials))
    assert response.status_code == 422
    assert ollama_server.requests == []


def test_rate_limit_has_retry_header(client, credentials, engine):
    change_key(engine, credentials[1], {"requests_per_minute": 1})
    first = client.post("/api/chat", json=chat_body(), headers=authorization(credentials))
    assert first.status_code == 200
    response = client.post("/api/chat", json=chat_body(), headers=authorization(credentials))
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


@pytest.mark.parametrize("field", ["input_token_limit", "output_token_limit", "total_token_limit"])
def test_zero_budget_rejects_request(client, credentials, engine, field):
    change_key(engine, credentials[1], {field: 0})
    response = client.post("/api/chat", json=chat_body(), headers=authorization(credentials))
    assert response.status_code == 429
    assert response.json()["code"] == "quota_exceeded"


def test_concurrent_admission_cannot_overspend(engine, credentials):
    change_key(engine, credentials[1], {"input_token_limit": 2048})
    body = ChatRequest.model_validate(chat_body())

    def attempt(_index):
        try:
            reserve(engine, credentials[2], body)
            return "accepted"
        except GatewayError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert sorted(results) == ["accepted", "quota_exceeded"]


def test_truncated_response_preserves_reservation(client, credentials, engine):
    response = client.post(
        "/api/chat", json=chat_body("incomplete"), headers=authorization(credentials)
    )
    assert response.status_code == 502
    client.app.state.usage.flush()
    with Session(engine) as session:
        request = session.scalar(select(InferenceRequest))
        assert request.status == "unknown"
        assert request.input_tokens is None
        assert request.reserved_input_tokens == 2048


def test_body_size_limit(client, credentials):
    response = client.post("/api/chat", content=b"x" * 262145, headers=authorization(credentials))
    assert response.status_code == 413
