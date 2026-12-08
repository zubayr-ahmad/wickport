# Operations

## Client setup

Configure LangChain's `ChatOllama` client to send your gateway key.

```python
import os

from langchain_ollama import ChatOllama

model = ChatOllama(
    base_url="http://127.0.0.1:8000",
    model="smollm2:135m-instruct-q4_K_M",
    client_kwargs={"headers": {"Authorization": f"Bearer {os.environ['GATEWAY_API_KEY']}"}},
)
```

Use `stream: false` to get a single JSON response. The gateway accepts a restricted set of Ollama chat options. Its OpenAPI docs describe the supported request fields.

| Response | Meaning |
| --- | --- |
| `401` | Credentials are missing, invalid, expired, or revoked. |
| `429` | The key hit a rate or token limit. Rate limits include `Retry-After`. |
| `503` | Gateway capacity, storage, or the usage queue is unavailable. |
| `502` or `504` | The inference engine failed or timed out before response headers. |

Errors include an `error` message and a stable `code`. After streaming starts, an upstream failure appears as a final NDJSON error record. Admitted inference requests include `X-Request-ID`. The health endpoint checks process liveness. Use an authenticated model-list or chat request to check the rest of the stack.

## Administration

These examples use a host installation. In Compose, replace `uv run wickport-admin` with `docker compose exec gateway wickport-admin`.

```sh
uv run wickport-admin user-add "Example service"
uv run wickport-admin key-create USER_ID "Integration key" \
  --rpm 10 --input-budget 100000 --output-budget 20000 --total-budget 120000
uv run wickport-admin key-update KEY_ID --rpm 5 --output-budget 30000
uv run wickport-admin key-revoke KEY_ID
uv run wickport-admin user-status USER_ID --no-active
uv run wickport-admin usage --key-id KEY_ID --all-time
```

The gateway uses UTC (UTC+00:00) for stored timestamps, logs, and quota days. Each key defaults to 10 requests per rolling minute and 10 million input and 10 million output tokens per UTC day. The combined cap is optional. Zero blocks usage in that category. `key-update` accepts `-1` to remove a token cap. Use `--expires-at` with a future ISO 8601 timestamp that includes an offset to expire a key. Usage reports default to the current UTC day. Revocation prevents new admissions and lets requests already admitted finish.

Admin commands require filesystem and database access. Restrict who can execute the commands or read the gateway's storage. The database stores hashes of the random keys and their visible prefixes.

### Accounting and capacity

Before inference, the gateway reserves the full selected context and output allowances. With the default `model-set` settings, this requires 2,048 input tokens and 512 output tokens, even for a short prompt. Request smaller `options.num_ctx` and `options.num_predict` to reserve less. Prompt, history, tools, and output share the model's context. Check the registered context and output limits against your Ollama runtime and model before relying on quota enforcement.

The final Ollama token counts are committed to a local durable queue and reconciled in the background. A completed request can briefly hold its reservation until reconciliation. Failed or interrupted requests without reliable final counts can remain `unknown`. A request belongs to the UTC day on which it was admitted.

```sh
uv run wickport-admin request-list --status unknown
uv run wickport-admin request-resolve REQUEST_ID --input-tokens 100 --output-tokens 30
```

Use zero counts only after confirming the engine consumed zero tokens. Keep the database and `data/usage/` together across upgrades. Back them up together with the process stopped. Each database and usage directory pair supports one gateway process. The default permits one active generation and four queued requests, with a 30-second wait limit. Set `MAX_WAITING_REQUESTS=0` to reject while busy.

## Configuration and deployment

The host setup reads environment variables or an optional `.env`. See [the example configuration](../.env.example) for the available settings. Compose uses local SQLite and the bundled Ollama service by default. The Compose project environment supports `GATEWAY_PORT` and `OLLAMA_IMAGE` for choosing the local port and upstream image. To change gateway runtime settings in Compose, set them in the gateway service environment through a Compose override.

For remote clients, use an HTTPS reverse proxy on the host and forward requests to the gateway's loopback port. Configure the proxy to pass through streaming responses and keep Ollama private. Store the proxy configuration and any real credentials on the deployment host.

The default host database is `sqlite:///data/gateway.db`. To store it elsewhere, set `DATABASE_URL` to the desired SQLite path and give the gateway write access to its parent directory.

Optional Redis caches authentication and admission data. SQLite durably records reservations. Leave `REDIS_URL` empty to use SQLite directly. Use the same loopback Redis URL for the gateway and admin CLI so revocations can invalidate the cache. If invalidation fails, cached credentials can remain usable for up to the 30-second authentication TTL.

Logs are JSON and rotate daily at UTC midnight or after 5 MB. CLI audit logs live under `logs/admin/`. Set host log retention as needed.

## Diagnostics

This command checks connectivity and transaction support on the configured database.

```sh
uv run python scripts/check_database.py
```

The benchmark compares time to first visible output, prompt processing time, and generation speed.

```sh
uv run python scripts/benchmark_inference.py --gateway \
  --base-url http://127.0.0.1:8000 --model smollm2:135m-instruct-q4_K_M --context 2048 --threads 2 --runs 2
```

The benchmark reads `GATEWAY_API_KEY` from the environment or an ignored local `.env`. The adapter defaults to two CPU threads and one hour of model retention. Use `--threads 1` to compare. Run workloads with realistic prompt lengths and tool schemas when comparing hosts or models.

The [Postman simulation](../postman/simulations/gateway.sim.yaml) covers normal, failed, and truncated Ollama responses without loading a model. Run the simulator and the check in separate terminals.

```sh
postman simulation run postman/simulations/gateway.sim.yaml --port 4010 --no-history
uv run python scripts/check_simulation.py
```
