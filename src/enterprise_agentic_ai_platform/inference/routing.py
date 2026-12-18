import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

import httpx
import yaml  # type: ignore[import-untyped]
from pydantic import Field, SecretStr, TypeAdapter

from ..evaluation.models import ID
from ..llmops.contracts import Contract, load
from .contracts import ConfigurationError, Identifier, InferenceProvider, Profile
from .providers import OpenAICompatibleProvider, VLLMProvider

type Env = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]*$")]


class Endpoint(Contract):
    kind: Literal["vllm", "openai"]
    base_url_env: Env
    api_key_env: Env
    models: dict[Profile, Env]


class Policy(Contract):
    attempt_seconds: float = Field(gt=0, le=300)
    deadline_seconds: float = Field(gt=0, le=600)
    attempts: int = Field(ge=1, le=5)
    backoff_seconds: float = Field(ge=0, le=2)
    fallback_on: list[Literal["timeout", "transient"]]


class Routing(Contract):
    providers: dict[ID, Endpoint]
    routes: dict[Profile, list[ID]]
    policy: Policy


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, InferenceProvider] = {}

    def register(self, name: str, provider: InferenceProvider) -> None:
        if name in self._providers:
            raise ConfigurationError
        self._providers[name] = provider

    def lookup(self, name: str) -> InferenceProvider:
        try:
            return self._providers[name]
        except KeyError:
            raise ConfigurationError from None


@dataclass(frozen=True)
class Candidate:
    name: str
    model: str
    provider: InferenceProvider


class ModelRouter:
    def __init__(
        self,
        config: Routing,
        env: Mapping[str, str],
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.policy = config.policy
        registry = ProviderRegistry()
        self.routes: dict[Profile, tuple[Candidate, ...]] = {}
        for name, endpoint in config.providers.items():
            cls = VLLMProvider if endpoint.kind == "vllm" else OpenAICompatibleProvider
            registry.register(
                name,
                cls(
                    env[endpoint.base_url_env],
                    SecretStr(env.get(endpoint.api_key_env, "")),
                    self.policy.attempt_seconds,
                    transport,
                ),
            )
        if len(config.routes) != 3:
            raise ConfigurationError
        for profile, names in config.routes.items():
            if not names or len(set(names)) != len(names):
                raise ConfigurationError
            self.routes[profile] = tuple(
                Candidate(
                    name,
                    TypeAdapter(Identifier).validate_python(
                        env[config.providers[name].models[profile]]
                    ),
                    registry.lookup(name),
                )
                for name in names
            )

    def resolve(self, profile: Profile) -> tuple[Candidate, ...]:
        return self.routes[profile]


def load_router(
    path: Path = Path("configs/inference/routing.yaml"),
    env: Mapping[str, str] = os.environ,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ModelRouter:
    try:
        config = Routing.model_validate(load(path))
        return ModelRouter(config, env, transport)
    except (ValueError, KeyError, OSError, yaml.YAMLError):
        raise ConfigurationError from None
