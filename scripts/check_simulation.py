"""Exercise the real gateway against the local Postman Ollama simulation."""

from pathlib import Path
from tempfile import TemporaryDirectory

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from gateway.admin import add_user, issue_key, save_model
from gateway.config import Settings
from gateway.database import create_database
from gateway.main import create_app
from gateway.schemas import KeyLimits, ModelConfiguration


def main() -> None:
    Path("data").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="data") as directory:
        root = Path(directory).resolve()
        settings = Settings(
            _env_file=None,
            database_url=f"sqlite:///{(root / 'simulation.db').as_posix()}",
            data_dir=root / "data",
            log_dir=root / "logs",
            ollama_url="http://127.0.0.1:4010",
            upstream_timeout=5,
        )
        config = Config("alembic.ini")
        config.attributes["settings"] = settings
        command.upgrade(config, "head")
        engine = create_database(settings)
        model = "smollm2:135m-instruct-q4_K_M"
        save_model(engine, ModelConfiguration(alias=model, ollama_tag=model), True)
        user_id = add_user(engine, "simulation", None)
        _, raw_key = issue_key(engine, user_id, "simulation", KeyLimits(), None)
        with TestClient(create_app(settings)) as client:
            client.app.state.inference.upstream.client.headers["x-mock-slug"] = "ollama"
            headers = {"Authorization": f"Bearer {raw_key}"}
            body = {
                "model": model,
                "messages": [{"role": "user", "content": "hello"}],
                "stream": False,
            }
            response = client.post("/api/chat", headers=headers, json=body)
            assert response.status_code == 200, response.text
            assert response.json()["message"]["content"] == "Hello world"
            body["messages"][0]["content"] = "upstream-error"
            assert client.post("/api/chat", headers=headers, json=body).status_code == 502
            body["messages"][0]["content"] = "incomplete"
            assert client.post("/api/chat", headers=headers, json=body).status_code == 502
            client.app.state.usage.flush()
        engine.dispose()
    print("Postman simulation passed: chat, upstream error, and incomplete stream.")


if __name__ == "__main__":
    main()
