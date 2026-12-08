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
        "model": "qwen2.5:3b",
        "messages": [{"role": "user", "content": content}],
        "stream": stream,
    }


def authorization(credentials):
    return {"Authorization": f"Bearer {credentials[2]}"}


def test_requires_bearer_key(client):
    response = client.post("/api/chat", json=chat_body())
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_invalid_key_is_rejected(client):
    response = client.get("/api/tags", headers={"Authorization": "Bearer incorrect"})
    assert response.status_code == 401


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
    assert chunks[-1]["model"] == "qwen2.5:3b"
    assert chunks[-1]["done"] is True
    assert ollama_server.requests[0]["model"] == "qwen2.5:3b"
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


def test_requests_one_hour_retention_without_changing_model_default_thinking(
    client, credentials, ollama_server
):
    response = client.post("/api/chat", json=chat_body(), headers=authorization(credentials))
    assert response.status_code == 200
    assert ollama_server.requests[0]["keep_alive"] == "1h"
    assert "think" not in ollama_server.requests[0]


def test_can_disable_thinking_and_limit_cpu_threads(client, credentials, ollama_server):
    body = {**chat_body(), "think": False, "options": {"num_thread": 2}}
    response = client.post("/api/chat", json=body, headers=authorization(credentials))
    assert response.status_code == 200
    assert ollama_server.requests[0]["think"] is False
    assert ollama_server.requests[0]["options"]["num_thread"] == 2


@pytest.mark.parametrize("threads", [0, -1, 3])
def test_rejects_thread_counts_outside_supported_range(client, credentials, ollama_server, threads):
    body = {**chat_body(), "options": {"num_thread": threads}}
    response = client.post("/api/chat", json=body, headers=authorization(credentials))
    assert response.status_code == 422
    assert ollama_server.requests == []


def test_registry_lists_exact_model_name(client, credentials):
    response = client.get("/api/tags", headers=authorization(credentials))
    assert response.json()["models"][0]["name"] == "qwen2.5:3b"
    assert response.json()["models"][0]["model"] == "qwen2.5:3b"


def test_cannot_bypass_output_cap(client, credentials):
    body = chat_body()
    body["options"] = {"num_predict": -1}
    response = client.post("/api/chat", json=body, headers=authorization(credentials))
    assert response.status_code == 422


def test_context_limit_checked_before_upstream(client, credentials, ollama_server):
    body = chat_body()
    body["options"] = {"num_ctx": 32769}
    response = client.post("/api/chat", json=body, headers=authorization(credentials))
    assert response.status_code == 422
    assert ollama_server.requests == []


def test_rate_limit_has_retry_header(client, credentials, engine):
    change_key(engine, credentials[1], {"requests_per_minute": 1})
    client.post("/api/chat", json=chat_body(), headers=authorization(credentials))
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


def test_stream_error_uses_ollama_error_record(client, credentials, engine):
    response = client.post(
        "/api/chat", json=chat_body("incomplete", stream=True), headers=authorization(credentials)
    )
    assert json.loads(response.text.splitlines()[-1])["code"] == "incomplete_upstream_response"
    client.app.state.usage.flush()
    with Session(engine) as session:
        request = session.get(InferenceRequest, response.headers["x-request-id"])
        assert request.http_status == 200
        assert request.status == "unknown"


def test_upstream_error_does_not_leak_body(client, credentials):
    response = client.post(
        "/api/chat", json=chat_body("upstream-error"), headers=authorization(credentials)
    )
    assert response.status_code == 502
    assert response.json()["code"] == "upstream_error"


def test_body_size_limit(client, credentials):
    response = client.post("/api/chat", content=b"x" * 262145, headers=authorization(credentials))
    assert response.status_code == 413


def test_unknown_model_rejected(client, credentials):
    body = chat_body()
    body["model"] = "unregistered"
    response = client.post("/api/chat", json=body, headers=authorization(credentials))
    assert response.status_code == 404
