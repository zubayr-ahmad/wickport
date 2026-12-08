# Contributing to Wickport

## Before you open a pull request

Fork Wickport and make a branch from the latest `main`. Keep the pull request focused on one change. Open an issue first for changes to the API, database schema, deployment, or inference providers.

For a bug report, include your Wickport version, how you installed it, steps to reproduce it, and what you expected to happen. Remove API keys and private host details from examples and logs.

## Run the checks

Follow the [development setup](README.md#development). GitHub Actions runs these commands for every pull request.

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
```

For a bug fix, add a small test that reproduces the bug when practical. If an existing test needs to change, explain what behavior it should check and why. For changes to Docker, startup, migrations, or the Ollama connection, also run the Compose smoke test against your branch. It needs Docker Compose, Bash, curl, and jq.

```sh
COMPOSE_PROJECT_NAME=wickport-pr-smoke bash tests/compose.sh
```

Run it with port 8000 available or set `GATEWAY_PORT` to a free port. Stop the test stack with `docker compose -p wickport-pr-smoke down` when finished.

## Open the pull request

Open the PR against `main`. Explain why the change is needed and include the tests or manual checks you ran. Update the relevant docs if the API or setup changes. Include a short request or CLI example for changes people can see in the API or CLI.

Before merging, the maintainer reviews the diff, checks that CI passed on the latest changes, and makes sure review conversations are resolved. If a check fails, open its log and fix the cause on the PR branch before merging.
