# Wickport

Self-host an authenticated API for models running in Ollama. Give each application or user a named API key, set request and daily token limits, and track input and output usage.

| Capability | What you get |
| --- | --- |
| Ollama-compatible chat | Streaming, tool calls, and structured JSON through `POST /api/chat` |
| Access control | Named Bearer keys, optional expiry, and revocation through a local CLI |
| Usage limits | Per-key requests per minute and daily input, output, and combined token budgets |
| Storage | SQLite with a durable queue for usage accounting |

## Quickstart with Docker Compose

Run these commands from the checkout root with Docker and Compose installed. To use a published image instead, see [Install a release](docs/releases.md).

```sh
docker compose up --build --wait
docker compose exec ollama ollama pull smollm2:135m-instruct-q4_K_M
docker compose exec gateway wickport-admin model-set smollm2:135m-instruct-q4_K_M
docker compose exec gateway wickport-admin onboard
```

Allow time and disk space for the first image and model downloads. The example uses a small [SmolLM2 model](https://ollama.com/library/smollm2:135m-instruct-q4_K_M) for the first request. Onboarding creates a user and key together. Save the `api_key` from its output. The gateway shows the raw key only at creation.

The API listens at `http://127.0.0.1:8000`. Compose keeps Ollama on the private container network and stores models, the SQLite database, and the usage queue in named volumes. `docker compose down` stops the stack and keeps its data. Use `GATEWAY_PORT` to select another local port. The default Compose setup uses CPU inference. See the [Ollama Docker guide](https://docs.ollama.com/docker) for GPU configuration.

## Run against Ollama already installed on your host

Start Ollama on loopback and install [uv](https://docs.astral.sh/uv/getting-started/installation/). This project uses Python 3.14. Run these commands from the checkout root.

```sh
ollama pull smollm2:135m-instruct-q4_K_M
uv sync --locked
uv run alembic upgrade head
uv run wickport-admin model-set smollm2:135m-instruct-q4_K_M
uv run wickport-admin onboard
uv run uvicorn gateway.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

The defaults work without an environment file. Copy [`.env.example`](.env.example) to `.env` if you need custom settings.

## Make an authenticated request

Set `GATEWAY_API_KEY` in your shell to the key you saved.

```sh
curl --fail-with-body --no-buffer http://127.0.0.1:8000/api/chat \
  -H "Authorization: Bearer $GATEWAY_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"smollm2:135m-instruct-q4_K_M","messages":[{"role":"user","content":"Hello"}],"stream":true}'
```

In PowerShell, the same request with a single JSON response looks like this.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/chat -Method Post `
  -Headers @{ Authorization = "Bearer $env:GATEWAY_API_KEY" } `
  -ContentType 'application/json' `
  -Body '{"model":"smollm2:135m-instruct-q4_K_M","messages":[{"role":"user","content":"Hello"}],"stream":false}'
```

| Route | Purpose |
| --- | --- |
| `POST /api/chat` | Chat with Bearer authentication. Streams NDJSON by default. |
| `GET /api/tags` | List active registered models with Bearer authentication. |
| `GET /health` | Check process liveness. |
| `GET /docs` | Browse the gateway's OpenAPI documentation. |

Clients send their conversation history and execute any requested tools. The gateway uses Ollama's chat API format. See the [operations guide](docs/operations.md) for errors, accounting, and HTTPS.

## Manage access and models

Run the admin CLI as `docker compose exec gateway wickport-admin` in Compose or `uv run wickport-admin` on the host. Use `--help` to see all commands. The commands below show how to review usage, list keys, and revoke a key in Compose.

```sh
docker compose exec gateway wickport-admin usage
docker compose exec gateway wickport-admin key-list
docker compose exec gateway wickport-admin key-revoke KEY_ID
```

To add another model, pull it into Ollama and register its tag with `wickport-admin model-set`. Use the registered name in chat requests.

Budgets reset at midnight UTC. Each key has independent limits shared across all active models. The gateway reserves the configured context and output allowance at admission, then reconciles actual usage after inference.

## Optional web console

Enable the [web console](docs/console.md) to manage models, users, API keys, and usage from your browser.

## Development

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

The test suite uses a temporary SQLite database and an Ollama stand-in. Create migrations with sequential revision IDs, starting with `001_initial_schema.py`. For the next schema change, run `uv run alembic revision --autogenerate --rev-id 002 -m "Describe schema change"` against an up-to-date development database and review the generated migration. The [release workflow](docs/releases.md#publish-a-release) also checks a real model in Compose.

[Operations](docs/operations.md) · [Releases](docs/releases.md) · [MIT license](LICENSE)
