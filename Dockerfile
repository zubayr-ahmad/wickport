FROM node:22-slim AS web-builder
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/index.html web/vite.config.js ./
COPY web/src ./src
RUN npm run build

FROM python:3.14-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.10.0 /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock LICENSE ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
ARG WICKPORT_BUILD_VERSION=0.0.0.dev0
RUN SETUPTOOLS_SCM_PRETEND_VERSION="$WICKPORT_BUILD_VERSION" \
    uv sync --locked --no-dev --no-editable \
    && .venv/bin/python -c 'import sys; from importlib.metadata import version; assert version("wickport") == sys.argv[1]' "$WICKPORT_BUILD_VERSION"

FROM python:3.14-slim
LABEL org.opencontainers.image.title="Wickport" org.opencontainers.image.licenses="MIT"
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd --system gateway && useradd --system --gid gateway gateway \
    && install -d -o gateway -g gateway -m 0700 /app/data
COPY --from=builder /app/.venv ./.venv
COPY --from=web-builder /web/dist ./web/dist
COPY alembic.ini LICENSE ./
COPY migrations ./migrations
USER gateway
EXPOSE 8000
CMD ["sh", "-c", "umask 077 && alembic upgrade head && exec uvicorn gateway.main:create_app --factory --host 0.0.0.0 --port 8000 --workers 1 --no-access-log --timeout-graceful-shutdown 30"]
