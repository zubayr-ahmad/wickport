import json
from collections.abc import AsyncIterator

import httpx
from pydantic import ValidationError

from gateway.errors import GatewayError
from gateway.schemas import Admission, ChatRequest, OllamaChunk


class OllamaAdapter:
    """Talk only to the existing local Ollama daemon; never install or manage it."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def chat(self, body: ChatRequest, admission: Admission) -> AsyncIterator[OllamaChunk]:
        payload = body.model_dump(exclude_none=True)
        payload["model"] = admission.ollama_tag
        payload["stream"] = True
        payload["keep_alive"] = "1h"
        payload["options"].update(
            num_ctx=admission.context_tokens,
            num_predict=admission.output_tokens,
            temperature=admission.temperature,
        )
        payload["options"].setdefault("num_thread", 2)
        try:
            async with self.client.stream("POST", "/api/chat", json=payload) as response:
                if response.status_code != 200:
                    raise GatewayError(
                        "upstream_error", "Inference engine rejected the request", 502
                    )
                async for chunk in read_chunks(response, admission.model_alias):
                    yield chunk
        except httpx.TimeoutException as error:
            raise GatewayError("upstream_timeout", "Inference engine timed out", 504) from error
        except httpx.HTTPError as error:
            raise GatewayError(
                "upstream_unavailable", "Inference engine is unavailable", 502
            ) from error


async def read_chunks(response: httpx.Response, alias: str) -> AsyncIterator[OllamaChunk]:
    """Validate engine output and expose the public model alias."""
    try:
        async for line in response.aiter_lines():
            if not line:
                continue
            chunk = OllamaChunk.model_validate_json(line)
            chunk.model = alias
            yield chunk
            if chunk.done:
                return
    except (ValidationError, json.JSONDecodeError) as error:
        raise GatewayError(
            "invalid_upstream_response", "Invalid inference engine response", 502
        ) from error
    raise GatewayError("incomplete_upstream_response", "Inference ended without final usage", 502)
