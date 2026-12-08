import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager
from time import monotonic

import anyio
from sqlalchemy import Engine

from gateway.accounting import UsageWorker
from gateway.cache import AccessCache
from gateway.config import Settings
from gateway.contracts import InferenceEngine
from gateway.errors import GatewayError
from gateway.models import utcnow
from gateway.repository import reserve
from gateway.schemas import Admission, ChatRequest, OllamaChunk, RequestStatus, UsageEvent

logger = logging.getLogger(__name__)


class Capacity:
    def __init__(self, max_waiting: int, timeout: float) -> None:
        self.semaphore = asyncio.Semaphore(1)
        self.occupancy = 0
        self.limit = max_waiting + 1
        self.timeout = timeout

    async def acquire(self) -> None:
        if self.occupancy >= self.limit:
            raise GatewayError("server_busy", "Inference capacity is full", 503, retry_after=5)
        self.occupancy += 1
        try:
            await asyncio.wait_for(self.semaphore.acquire(), timeout=self.timeout)
        except TimeoutError as error:
            self.occupancy -= 1
            raise GatewayError("queue_timeout", "Inference queue wait expired", 503, 5) from error
        except asyncio.CancelledError:
            self.occupancy -= 1
            raise

    def release(self) -> None:
        self.semaphore.release()
        self.occupancy -= 1


class InferenceService:
    def __init__(
        self,
        engine: Engine,
        upstream: InferenceEngine,
        usage: UsageWorker,
        settings: Settings,
        cache: AccessCache | None = None,
    ) -> None:
        self.cache = cache
        self.engine = engine
        self.upstream = upstream
        self.usage = usage
        self.capacity = Capacity(settings.max_waiting_requests, settings.queue_wait_timeout)
        self.timeout = settings.upstream_timeout

    async def admit(self, raw_key: str, body: ChatRequest) -> Admission:
        started = monotonic()
        await self.capacity.acquire()
        acquired = monotonic()
        try:
            await anyio.to_thread.run_sync(self.usage.check_capacity)
            admission = await anyio.to_thread.run_sync(
                reserve, self.engine, raw_key, body, self.cache
            )
            logger.info(
                f"inference_admitted request_id={admission.request_id} "
                f"queue_ms={int((acquired - started) * 1000)} "
                f"admission_ms={int((monotonic() - acquired) * 1000)}"
            )
            return admission
        except BaseException:
            self.capacity.release()
            raise

    @asynccontextmanager
    async def execute(
        self, admission: Admission, body: ChatRequest
    ) -> AsyncIterator[AsyncIterator[OllamaChunk]]:
        try:
            event = UsageEvent(
                request_id=admission.request_id,
                status=RequestStatus.UNKNOWN,
                http_status=200 if body.stream else 502,
                finished_at=utcnow(),
                duration_ms=0,
                error_code="inference_interrupted",
            )
            started = monotonic()
            try:
                async with (
                    asyncio.timeout(self.timeout),
                    aclosing(self.upstream.chat(body, admission)) as upstream_chunks,
                ):
                    yield self._track_usage(upstream_chunks, event, admission)
            except TimeoutError as error:
                event.http_status = 200 if body.stream else 504
                event.error_code = "upstream_timeout"
                raise GatewayError("upstream_timeout", "Inference engine timed out", 504) from error
            except GatewayError as error:
                event.http_status = 200 if body.stream else error.status
                event.error_code = error.code
                raise
            finally:
                event.finished_at = utcnow()
                event.duration_ms = int((monotonic() - started) * 1000)
                # Starlette cancels disconnected streams. Finish the tiny local commit anyway.
                with anyio.CancelScope(shield=True):
                    await anyio.to_thread.run_sync(self.usage.put, event)
                logger.info(
                    f"inference_finished request_id={admission.request_id} "
                    f"status={event.status} duration_ms={event.duration_ms}"
                )
        finally:
            self.capacity.release()

    async def _track_usage(
        self,
        chunks: AsyncIterator[OllamaChunk],
        event: UsageEvent,
        admission: Admission,
    ) -> AsyncIterator[OllamaChunk]:
        started = monotonic()
        output_seen = False
        async for chunk in chunks:
            if not output_seen and (chunk.message.content or chunk.message.tool_calls):
                output_seen = True
                logger.info(
                    f"inference_first_output request_id={admission.request_id} "
                    f"engine_wait_ms={int((monotonic() - started) * 1000)}"
                )
            if chunk.done:
                if chunk.prompt_eval_count is None or chunk.eval_count is None:
                    raise GatewayError("missing_usage", "Inference engine omitted token usage", 502)
                event.input_tokens = chunk.prompt_eval_count
                event.output_tokens = chunk.eval_count
                event.status, event.http_status, event.error_code = (
                    RequestStatus.COMPLETED,
                    200,
                    None,
                )
                if (
                    chunk.prompt_eval_count > admission.context_tokens
                    or chunk.eval_count > admission.output_tokens
                ):
                    logger.error(f"engine_exceeded_reservation request_id={admission.request_id}")
            yield chunk


async def collect_chat_response(chunks: AsyncIterator[OllamaChunk]) -> dict:
    """Combine streamed message fields using metadata from the final chunk."""
    content_parts, thinking_parts, tool_calls = [], [], []
    final_chunk = None
    async for chunk in chunks:
        content_parts.append(chunk.message.content)
        if chunk.message.thinking:
            thinking_parts.append(chunk.message.thinking)
        tool_calls.extend(chunk.message.tool_calls or [])
        final_chunk = chunk
    if final_chunk is None or not final_chunk.done:
        raise GatewayError(
            "incomplete_upstream_response", "Inference ended without final usage", 502
        )

    response = final_chunk.model_dump(exclude_none=True)
    message = response["message"]
    message["content"] = "".join(content_parts)
    if thinking_parts:
        message["thinking"] = "".join(thinking_parts)
    if tool_calls:
        message["tool_calls"] = [call.model_dump() for call in tool_calls]
    return response
