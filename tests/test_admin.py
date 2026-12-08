import json
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from gateway.cli import app
from gateway.models import ApiKey, User

runner = CliRunner()


def test_cli_issues_named_key_and_stores_only_hash(engine, settings, monkeypatch):
    monkeypatch.setenv("LOG_DIR", str(settings.log_dir))
    created = runner.invoke(app, ["user-add", "Example user"])
    assert created.exit_code == 0
    user_id = json.loads(created.stdout)["user_id"]
    issued = runner.invoke(
        app, ["key-create", user_id, "Integration key", "--input-budget", "10000"]
    )
    assert issued.exit_code == 0
    result = json.loads(issued.stdout)
    assert result["name"] == "Integration key"
    assert result["api_key"].startswith("mg_")
    with Session(engine) as session:
        key = session.get(ApiKey, result["key_id"])
        assert key.name == "Integration key"
        assert key.key_hash != result["api_key"]
        assert key.input_token_limit == 10000
        assert UUID(key.id).version == 7
        assert session.get(User, user_id).created_at.tzinfo is not None
    listing = runner.invoke(app, ["key-list"])
    assert result["api_key"] not in listing.stdout
    audit = "".join(path.read_text() for path in settings.log_dir.rglob("*.log"))
    assert result["api_key"] not in audit


def test_usage_report_includes_key_names(engine, credentials):
    from gateway.admin import usage
    from gateway.repository import reserve
    from gateway.schemas import ChatRequest

    reserve(
        engine,
        credentials[2],
        ChatRequest(
            model="qwen2.5:3b",
            messages=[{"role": "user", "content": "hello"}],
        ),
    )
    assert usage(engine, credentials[1], 10, 0)[0]["key_name"] == "Example integration"


def test_cli_can_clear_budget_without_changing_other_limits(
    engine, settings, credentials, monkeypatch
):
    monkeypatch.setenv("LOG_DIR", str(settings.log_dir))
    first = runner.invoke(app, ["key-update", credentials[1], "--input-budget", "100"])
    assert first.exit_code == 0
    second = runner.invoke(app, ["key-update", credentials[1], "--input-budget", "-1"])
    assert second.exit_code == 0
    with Session(engine) as session:
        key = session.scalar(select(ApiKey).where(ApiKey.id == credentials[1]))
        assert key.input_token_limit is None
        assert key.requests_per_minute == 10


def test_cli_registers_exact_model_name_without_a_second_tag(engine, settings, monkeypatch):
    from gateway.models import Model

    monkeypatch.setenv("LOG_DIR", str(settings.log_dir))
    result = runner.invoke(
        app,
        [
            "model-set",
            "qwen2.5:1.5b-instruct-q4_K_M",
            "--context",
            "32768",
            "--output-tokens",
            "8192",
            "--default-context",
            "8192",
            "--default-output",
            "512",
        ],
    )
    assert result.exit_code == 0, result.output
    with Session(engine) as session:
        model = session.scalar(select(Model).where(Model.alias == "qwen2.5:1.5b-instruct-q4_K_M"))
        assert model.ollama_tag == model.alias
        assert model.default_context_tokens == 8192
        assert model.max_context_tokens == 32768
