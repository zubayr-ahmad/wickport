import json

from sqlalchemy.orm import Session
from typer.testing import CliRunner

from gateway.cli import app
from gateway.models import ApiKey
from gateway.security import hash_key

runner = CliRunner()


def test_cli_issues_named_key_and_stores_only_hash(engine):
    created = runner.invoke(app, ["user-add", "Example user"])
    assert created.exit_code == 0
    user_id = json.loads(created.stdout)["user_id"]
    issued = runner.invoke(
        app, ["key-create", user_id, "Integration key", "--input-budget", "10000"]
    )
    assert issued.exit_code == 0
    result = json.loads(issued.stdout)
    assert result["name"] == "Integration key"
    assert result["api_key"].startswith("wickport_")
    with Session(engine) as session:
        key = session.get(ApiKey, result["key_id"])
        assert key.name == "Integration key"
        assert key.key_hash == hash_key(result["api_key"])
        assert key.key_prefix == result["api_key"][:16]
        assert key.input_token_limit == 10000
    listing = runner.invoke(app, ["key-list"])
    assert result["api_key"] not in listing.stdout
    assert result["api_key"] not in issued.stderr
