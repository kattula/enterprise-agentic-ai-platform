from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator

from ..core.config import Settings
from ..evaluation.models import ID, unique
from ..rag.generation import FakeProvider, OpenAIProvider, Provider
from .contracts import Contract, PromptRef, Text, load
from .prompts import PromptRegistry


class GenerationParameters(Contract):
    max_tokens: int | None = Field(default=None, gt=0)


class ModelEntry(Contract):
    id: ID
    provider: Literal["fake", "openai"]
    model_name: Text
    task: Literal["rag-answer"]
    prompt: PromptRef
    generation: GenerationParameters
    stage: Literal["demo", "staging", "production"] | None = None
    metadata: dict[ID, Text] = Field(default_factory=dict)

    def bind(self, settings: Settings) -> Provider:
        """Use only the provider already enabled by application settings."""
        if settings.llm_provider != self.provider:
            raise ValueError("Provider mismatch")
        if self.provider == "fake":
            return FakeProvider()
        if (
            self.model_name != settings.llm_model
            or self.generation.max_tokens != settings.llm_max_output_tokens
        ):
            raise ValueError("Generation settings mismatch")
        return OpenAIProvider(settings)

    @model_validator(mode="after")
    def compatible(self) -> Self:
        if self.provider == "fake" and (
            self.model_name != "FakeProvider" or self.generation.max_tokens is not None
        ):
            raise ValueError("Unsupported FakeProvider configuration")
        if self.provider == "openai" and self.generation.max_tokens is None:
            raise ValueError("Missing max_tokens")
        return self


class Catalog(Contract):
    models: list[ModelEntry] = Field(min_length=1)


class ModelRegistry:
    def __init__(
        self,
        prompts: PromptRegistry,
        path: Path = Path("configs/llmops/model_registry.yaml"),
    ) -> None:
        entries = Catalog.model_validate(load(path)).models
        unique([m.id for m in entries])
        for m in entries:
            prompts.get(m.prompt.id, m.prompt.version)
        self._items = {m.id: m for m in entries}

    def list(self) -> list[ModelEntry]:
        return list(self._items.values())

    def get(self, id: str) -> ModelEntry:
        try:
            return self._items[id]
        except KeyError:
            raise ValueError("Unknown model") from None

    def select(self, task: str, stage: str) -> ModelEntry:
        matches = [m for m in self.list() if m.task == task and m.stage == stage]
        if len(matches) != 1:
            raise ValueError("Expected a single matching model")
        return matches[0]
