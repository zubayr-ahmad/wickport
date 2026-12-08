"""Real Redis access checks; CI supplies a disposable local service."""

import os

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from gateway.admin import change_key
from gateway.main import create_app
from gateway.models import utcnow


@pytest.mark.skipif(not os.environ.get("TEST_REDIS_URL"), reason="TEST_REDIS_URL not configured")
def test_real_redis_authentication_and_admission(settings, credentials, ollama_server, monkeypatch):
    url = os.environ["TEST_REDIS_URL"]
    settings.redis_url = SecretStr(url)
    monkeypatch.setenv("REDIS_URL", url)
    settings.ollama_url = f"http://127.0.0.1:{ollama_server.server_port}"
    headers = {"Authorization": f"Bearer {credentials[2]}"}
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/tags", headers=headers).status_code == 200
        response = client.post(
            "/api/chat",
            headers=headers,
            json={
                "model": "qwen2.5:3b",
                "stream": False,
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        assert response.status_code == 200
        assert response.json()["message"]["content"] == "Hello world"
        cache = client.app.state.cache
        from gateway.security import hash_key

        auth_key = f"gateway:auth:{hash_key(credentials[2])}"
        assert cache.client.exists(auth_key)
        change_key(client.app.state.engine, credentials[1], {"revoked_at": utcnow()})
        assert client.get("/api/tags", headers=headers).status_code == 401
        cache.client.delete(auth_key)
        for name in cache.client.scan_iter(f"gateway:budget:{cache.run_id}:*"):
            cache.client.delete(name)
