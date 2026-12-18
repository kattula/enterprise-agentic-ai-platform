from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..core.identity import TenantScope

type Profile = Literal["fast", "balanced", "quality"]
type Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}$")]
type Count = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]


class Message(BaseModel, extra="forbid", frozen=True):
    role: Literal["user", "assistant"]
    content: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)
    ]


class InferenceRequest(BaseModel, extra="forbid", frozen=True):
    profile: Profile
    messages: tuple[Message, ...] = Field(min_length=1, max_length=32)


class Usage(BaseModel):
    prompt_tokens: Count | None = None
    completion_tokens: Count | None = None
    total_tokens: Count | None = None


class Completion(BaseModel):
    model_config = ConfigDict(strict=True)
    text: str = Field(min_length=1, max_length=65536, pattern=r"\S")
    usage: Usage | None = None


class InferenceResponse(Completion):
    profile: Profile
    selected_provider: Identifier
    model: Identifier
    latency_ms: float
    attempt_count: int
    retry_count: int
    fallback_used: bool


class InferenceProvider(Protocol):
    async def generate(
        self, request: InferenceRequest, model: str, context: TenantScope
    ) -> Completion: ...


class InferenceError(Exception):
    pass


class PermanentError(InferenceError):
    pass


class ConfigurationError(PermanentError):
    pass


class TransientError(InferenceError):
    pass


class ProviderTimeout(TransientError):
    pass


class DeadlineExceeded(InferenceError):
    pass


class CandidatesExhausted(InferenceError):
    def __init__(self, attempts: int):
        self.attempts = attempts
        super().__init__("All inference candidates failed")
