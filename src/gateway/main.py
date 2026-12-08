import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from functools import partial

import anyio
import httpx
import portalocker
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from gateway.accounting import UsageWorker
from gateway.api import router
from gateway.cache import create_cache
from gateway.config import Settings
from gateway.database import create_database
from gateway.errors import GatewayError
from gateway.inference import InferenceService
from gateway.logging import configure_logging
from gateway.middleware import BodyLimitMiddleware
from gateway.ollama import OllamaAdapter
from gateway.repository import recover_interrupted

logger = logging.getLogger(__name__)


@asynccontextmanager
async def gateway_lifespan(app: FastAPI, *, settings: Settings) -> AsyncIterator[None]:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    async with AsyncExitStack() as resources:
        # One process owns admission and the durable usage queue.
        resources.enter_context(
            portalocker.Lock(str(settings.data_dir / "gateway.lock"), timeout=0)
        )
        listener = configure_logging(settings.log_dir, settings.log_level)
        resources.callback(listener.stop)
        database = create_database(settings)
        resources.callback(database.dispose)
        await anyio.to_thread.run_sync(recover_interrupted, database)

        upstream_client = await resources.enter_async_context(
            httpx.AsyncClient(
                base_url=settings.ollama_url,
                timeout=httpx.Timeout(settings.upstream_timeout, connect=5),
                limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
                trust_env=False,
            )
        )
        access_cache = create_cache(settings)
        resources.push_async_callback(anyio.to_thread.run_sync, access_cache.close)
        await anyio.to_thread.run_sync(access_cache.invalidate)

        usage_worker = UsageWorker(settings.data_dir, database, settings.max_pending_usage)
        resources.push_async_callback(anyio.to_thread.run_sync, usage_worker.close)
        usage_worker.start()

        app.state.engine = database
        app.state.usage = usage_worker
        app.state.cache = access_cache
        app.state.inference = InferenceService(
            database, OllamaAdapter(upstream_client), usage_worker, settings, access_cache
        )
        yield


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the gateway without touching a database until application startup."""
    settings = settings or Settings()
    app = FastAPI(
        title="Wickport",
        version="0.1.0",
        lifespan=partial(gateway_lifespan, settings=settings),
    )
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.include_router(router)

    @app.get("/health", include_in_schema=False)
    async def health() -> dict:
        return {"status": "ok"}

    @app.exception_handler(GatewayError)
    async def gateway_error(_request: Request, error: GatewayError) -> JSONResponse:
        headers = {}
        if error.status == 401:
            headers["WWW-Authenticate"] = "Bearer"
        if error.retry_after:
            headers["Retry-After"] = str(error.retry_after)
        return JSONResponse(
            {"error": error.message, "code": error.code}, error.status, headers=headers
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, _error: RequestValidationError) -> JSONResponse:
        return JSONResponse({"error": "Invalid request payload", "code": "validation_error"}, 422)

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(ValueError)
    async def database_error(_request: Request, error: Exception) -> JSONResponse:
        logger.error(f"database_operation_failed error_type={type(error).__name__}")
        return JSONResponse(
            {"error": "Database is unavailable", "code": "database_unavailable"}, 503
        )

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException) -> JSONResponse:
        return JSONResponse(
            {"error": "Request failed", "code": f"http_{error.status_code}"}, error.status_code
        )

    return app
