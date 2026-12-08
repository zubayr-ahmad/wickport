import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from gateway.admin import add_user, issue_key, save_model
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
        upstream_timeout=2,
    )
    engine = create_database(settings)
    try:
        save_model(
            engine,
            ModelConfiguration(
                alias="test-model",
                ollama_tag="example:latest",
                max_context_tokens=4096,
                max_output_tokens=1024,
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
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            first = {
                "model": payload["model"],
                "message": {"role": "assistant", "content": "Hello"},
                "done": False,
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
