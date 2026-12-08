from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from gateway.quotas import DEFAULT_DAILY_TOKENS


class UserCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, min_length=3, max_length=254)


class ApiKeyCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    expires_at: AwareDatetime | None = None


@dataclass(frozen=True)
class Admission:
    request_id: str
    api_key_id: str
    model_alias: str
    ollama_tag: str
    context_tokens: int
    output_tokens: int
    temperature: float


class RequestStatus(StrEnum):
    RESERVED = "reserved"
    COMPLETED = "completed"
    FAILED = "failed"
    UNKNOWN = "unknown"


class GenerationOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temperature: float | None = Field(default=None, ge=0, le=2)
    num_ctx: int | None = Field(default=None, gt=0)
    num_predict: int | None = Field(default=None, gt=0)
    num_thread: int | None = Field(default=None, ge=1, le=2)
    seed: int | None = None
    top_k: int | None = Field(default=None, ge=0)
    top_p: float | None = Field(default=None, ge=0, le=1)
    repeat_penalty: float | None = Field(default=None, gt=0)
    stop: list[str] | None = Field(default=None, max_length=16)


class FunctionCall(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    arguments: dict[str, Any]


class ToolCall(BaseModel):
    function: FunctionCall


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCall] | None = None
    tool_name: str | None = None
    thinking: str | None = None
    images: list[str] | None = Field(default=None, max_length=0)


class ToolFunction(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    parameters: dict[str, Any]


class Tool(BaseModel):
    type: Literal["function"] = "function"
    function: ToolFunction


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1, max_length=100)
    messages: list[Message] = Field(min_length=1, max_length=256)
    stream: bool = True
    think: bool | None = None
    tools: list[Tool] | None = Field(default=None, max_length=64)
    format: Literal["", "json"] | dict[str, Any] | None = None
    options: GenerationOptions = Field(default_factory=GenerationOptions)


class OllamaChunk(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str
    message: Message
    done: bool
    prompt_eval_count: int | None = Field(default=None, ge=0)
    eval_count: int | None = Field(default=None, ge=0)


class UsageEvent(BaseModel):
    request_id: str
    status: RequestStatus
    http_status: int
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    finished_at: datetime
    duration_ms: int = Field(ge=0)
    error_code: str | None = None

    @model_validator(mode="after")
    def validate_counts(self) -> UsageEvent:
        if self.status == RequestStatus.COMPLETED and (
            self.input_tokens is None or self.output_tokens is None
        ):
            raise ValueError("Completed requests require both token counts")
        return self


class KeyLimits(BaseModel):
    requests_per_minute: int = Field(default=10, gt=0)
    input_token_limit: int | None = Field(default=DEFAULT_DAILY_TOKENS, ge=0)
    output_token_limit: int | None = Field(default=DEFAULT_DAILY_TOKENS, ge=0)
    total_token_limit: int | None = Field(default=None, ge=0)


class ModelConfiguration(BaseModel):
    alias: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_.:-]+$")
    ollama_tag: str = Field(min_length=1, max_length=200)
    default_temperature: float = Field(default=0.7, ge=0, le=2)
    max_context_tokens: int = Field(default=2048, gt=0, le=131072)
    max_output_tokens: int = Field(default=512, gt=0, le=131072)
    default_context_tokens: int = Field(default=2048, gt=0)
    default_output_tokens: int = Field(default=512, gt=0)

    @model_validator(mode="after")
    def validate_defaults(self) -> ModelConfiguration:
        if (
            self.default_context_tokens > self.max_context_tokens
            or self.default_output_tokens > self.max_output_tokens
            or self.default_output_tokens > self.default_context_tokens
            or self.max_output_tokens > self.max_context_tokens
        ):
            raise ValueError(
                "Defaults must fit model limits and output must fit the shared context"
            )
        return self
