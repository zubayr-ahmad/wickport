FROM python:3.14-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.10.0 /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock LICENSE ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.14-slim
LABEL org.opencontainers.image.title="Wickport" org.opencontainers.image.licenses="MIT"
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd --system gateway && useradd --system --gid gateway gateway \
    && install -d -o gateway -g gateway -m 0700 /app/data /app/logs
COPY --from=builder /app/.venv ./.venv
COPY alembic.ini LICENSE ./
COPY migrations ./migrations
USER gateway
EXPOSE 8000
CMD ["sh", "-c", "umask 077 && alembic upgrade head && exec uvicorn gateway.main:create_app --factory --host 0.0.0.0 --port 8000 --workers 1 --no-access-log --timeout-graceful-shutdown 30"]
