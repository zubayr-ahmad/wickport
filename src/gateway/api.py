import json
from collections.abc import AsyncIterator
from typing import Annotated

import anyio
from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse, StreamingResponse

from gateway.errors import GatewayError
from gateway.inference import collect_chat_response
from gateway.repository import authenticate, list_models
from gateway.schemas import ChatRequest

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


async def authenticated_key(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is None or len(credentials.credentials) > 128:
        raise GatewayError("invalid_api_key", "Bearer API key required", 401)
    raw_key = credentials.credentials

    def verify_key() -> None:
        with Session(request.app.state.engine) as session:
            authenticate(session, raw_key, request.app.state.cache)

    # Check credentials before waiting for capacity. Admission checks them again on reservation.
    await anyio.to_thread.run_sync(verify_key)
    return raw_key


Key = Annotated[str, Depends(authenticated_key)]


@router.get("/api/tags")
async def models(request: Request, key: Key) -> dict:
    return {"models": await anyio.to_thread.run_sync(list_models, request.app.state.engine)}


@router.post("/api/chat", response_model=None)
async def chat(body: ChatRequest, request: Request, key: Key) -> JSONResponse | StreamingResponse:
    service = request.app.state.inference
    admission = await service.admit(key, body)
    headers = {"X-Request-ID": admission.request_id}
    if not body.stream:
        async with service.execute(admission, body) as chunks:
            payload = await collect_chat_response(chunks)
        return JSONResponse(payload, headers=headers)

    async def stream_chat() -> AsyncIterator[str]:
        try:
            async with service.execute(admission, body) as chunks:
                async for chunk in chunks:
                    yield f"{chunk.model_dump_json(exclude_none=True)}\n"
        except GatewayError as error:
            # Once headers are sent, Ollama clients consume failures as NDJSON error records.
            yield f"{json.dumps({'error': error.message, 'code': error.code})}\n"

    return StreamingResponse(
        stream_chat(),
        media_type="application/x-ndjson",
        headers={**headers, "X-Accel-Buffering": "no"},
    )
