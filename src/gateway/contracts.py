from collections.abc import AsyncIterator
from typing import Protocol

from gateway.schemas import Admission, ChatRequest, OllamaChunk


class InferenceEngine(Protocol):
    def chat(self, body: ChatRequest, admission: Admission) -> AsyncIterator[OllamaChunk]: ...
