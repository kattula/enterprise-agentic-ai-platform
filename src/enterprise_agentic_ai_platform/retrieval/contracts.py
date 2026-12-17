from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from ..ingestion.storage import ChunkRecord
from ..ingestion.storage.local import validate_tenant_id


@dataclass(frozen=True)
class Hit:
    chunk: ChunkRecord
    score: float
    rank: int = 1
    dense_rank: int | None = None
    dense_score: float | None = None
    bm25_rank: int | None = None
    bm25_score: float | None = None
    rrf_score: float | None = None
    rrf_rank: int | None = None


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    document_id: str | None = Field(None, min_length=1)
    section: str | None = Field(None, min_length=1)
    page_number: int | None = Field(None, ge=1)
    strategy: str | None = Field(None, min_length=1)

    def matches(self, chunk: ChunkRecord) -> bool:
        return all(
            getattr(chunk, key) == value
            for key, value in self.model_dump(exclude_none=True).items()
        )


NO_FILTERS = Filters()


def validate_request(tenant_id: str, top_k: int) -> None:
    validate_tenant_id(tenant_id)
    if type(top_k) is not int or top_k < 1:
        raise ValueError("Invalid top k")


class CandidateRetriever(Protocol):
    def retrieve(
        self, tenant_id: str, question: str, top_k: int, *, filters: Filters
    ) -> list[Hit]: ...


class Retriever(Protocol):
    def retrieve(self, tenant_id: str, question: str, top_k: int) -> list[Hit]: ...
