import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import fakeredis
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from redis.backoff import NoBackoff
from redis.retry import Retry

from gateway.admin import add_user, issue_key, save_model
from gateway.cache import AccessCache
from gateway.config import Settings
from gateway.database import create_database
from gateway.main import create_app
from gateway.schemas import KeyLimits, ModelConfiguration


@pytest.fixture
def settings(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'gateway.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    settings = Settings(
        _env_file=None,
        database_url=url,
        data_dir=tmp_path / "data",
        log_dir=tmp_path / "logs",
        upstream_timeout=2,
    )
    engine = create_database(settings)
    try:
        save_model(
            engine,
            ModelConfiguration(
                alias="qwen2.5:3b",
                ollama_tag="qwen2.5:3b",
                max_context_tokens=32768,
                max_output_tokens=8192,
            ),
            True,
        )
    finally:
        engine.dispose()
    return settings


@pytest.fixture
def engine(settings):
    engine = create_database(settings)
    yield engine
    engine.dispose()


@pytest.fixture
def credentials(engine):
    user_id = add_user(engine, "Example user", None)
    key_id, raw_key = issue_key(engine, user_id, "Example integration", KeyLimits(), None)
    return user_id, key_id, raw_key


@pytest.fixture
def ollama_server():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.requests.append(payload)
            if payload["messages"][0]["content"] == "upstream-error":
                self.send_response(500)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            first = {
                "model": payload["model"],
                "message": {"role": "assistant", "content": "Hello"},
                "done": False,
            }
            if payload["messages"][-1]["content"] == "tool-example":
                first["message"] = {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "search_web", "arguments": {"query": "example"}}}
                    ],
                }
            self.wfile.write(f"{json.dumps(first)}\n".encode())
            self.wfile.flush()
            if payload["messages"][0]["content"] == "incomplete":
                return
            final = {
                "model": payload["model"],
                "message": {"role": "assistant", "content": " world"},
                "done": True,
                "prompt_eval_count": 20,
                "eval_count": 5,
            }
            if first["message"].get("tool_calls"):
                final["message"]["content"] = ""
            self.wfile.write(f"{json.dumps(final)}\n".encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.requests = []
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
def client(settings, ollama_server):
    settings.ollama_url = f"http://127.0.0.1:{ollama_server.server_port}"
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def cache_client(client, monkeypatch):
    server = fakeredis.FakeServer()
    redis = fakeredis.FakeRedis(server=server, decode_responses=True, retry=Retry(NoBackoff(), 0))
    cache = AccessCache(redis)
    client.app.state.cache = cache
    client.app.state.inference.cache = cache
    monkeypatch.setattr("gateway.admin.invalidate_access_cache", cache.invalidate)
    yield client, redis, server
    redis.close()
