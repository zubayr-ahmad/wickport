# Web console

Wickport serves the console at `/ui/` when you enable it. The console provides operator access to models, users, API keys, quotas, request history, and token usage. The playground uses a client API key and applies the same limits as any other client.

## Enable with Docker Compose

Put these values in your private `.env` alongside `compose.yaml` and replace the example password with a long, random password.

```dotenv
WICKPORT_UI_ENABLED=true
WICKPORT_OPERATOR_EMAIL=operator@example.com
WICKPORT_OPERATOR_PASSWORD=replace-with-a-long-random-password
```

Run `docker compose up --build --wait -d` from a source checkout, or start a release image that includes the console. Open `http://localhost:8000/ui/` and enter the operator email and password. Keep the Compose port bound to loopback and serve remote access through an HTTPS reverse proxy. Point the proxy at the gateway so the UI and its API share the same origin.

The operator password is separate from client API keys. One operator login is configured per installation. Sessions expire after eight hours and end when the gateway restarts. Restart after changing the password. Secure cookies are enabled by default. For loopback-only development where your browser rejects them over HTTP, set `WICKPORT_UI_SECURE_COOKIE=false`.

API-only installations can omit these settings. They keep the same API and CLI.

## Develop the console

In `web/`, use Node 22.12 or later to run `npm ci` and `npm run build`. For a native gateway run, enable the console in the root `.env` and start the gateway from the repo root after building. The gateway reads the static files from `web/dist` by default.

Run `npm run dev` in `web/` for hot reload. Open the Vite server’s `/ui/` path while the gateway is running on port 8000. Vite proxies the API calls to the local gateway.
