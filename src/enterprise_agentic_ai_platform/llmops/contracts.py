from pathlib import Path
from typing import Annotated, Any

import yaml  # type: ignore[import-untyped]
from pydantic import ConfigDict, Field

from ..evaluation.models import ID, Mode, Model, Rate

type Text = Annotated[str, Field(min_length=1)]


class Contract(Model):
    model_config = ConfigDict(strict=True, frozen=True)


class PromptRef(Contract):
    id: ID
    version: str = Field(pattern=r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


class Candidate(Contract):
    model_id: ID
    prompt: PromptRef
    dataset: ID
    mode: Mode


class Policy(Contract):
    candidate: Candidate
    min_samples: int = Field(gt=0)
    min_recall_at_5: Rate
    min_mrr: Rate
    max_p95_latency_ms: float = Field(gt=0)


def unique_mapping(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in result:
            raise ValueError("Invalid or duplicate key")
        result[key] = value
    return result


class _Loader(yaml.SafeLoader):  # type: ignore[misc]
    def construct_mapping(self, node: Any, deep: bool = False) -> dict[str, Any]:
        return unique_mapping(self.construct_pairs(node, deep=deep))


def load(path: Path) -> Any:
    return yaml.load(path.read_text(encoding="utf8"), Loader=_Loader)
