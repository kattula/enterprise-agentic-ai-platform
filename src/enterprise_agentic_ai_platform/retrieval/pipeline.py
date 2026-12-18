from dataclasses import dataclass, field
from time import perf_counter

from pydantic import BaseModel

from enterprise_agentic_ai_platform.observability.tracing import operation

from ..core.config import RetrievalMode, Settings
from .contracts import NO_FILTERS, CandidateRetriever, Filters, Hit, validate_request
from .hybrid import HybridRetriever
from .reranker import RerankedRetriever, Reranker


class RankedChunk(BaseModel):
    chunk_id: str
    rank: int
    dense_rank: int | None
    bm25_rank: int | None
    rrf_rank: int | None
    rrf_score: float | None
    reranker_score: float | None


class RetrievalDebug(BaseModel):
    mode: RetrievalMode
    candidate_counts: dict[str, int]
    elapsed_ms: float
    reranker_status: str
    hits: list[RankedChunk]


@dataclass
class RetrievalPipeline:
    """One request, including its own diagnostics. No shared candidate state."""

    settings: Settings
    mode: RetrievalMode
    dense: CandidateRetriever | None
    sparse: CandidateRetriever
    reranker: Reranker | None
    filters: Filters = NO_FILTERS
    debug: RetrievalDebug = field(init=False)

    @operation("rag.retrieve")
    def retrieve(self, tenant_id: str, question: str, top_k: int) -> list[Hit]:
        validate_request(tenant_id, top_k)
        start = perf_counter()
        s = self.settings
        status = "disabled"
        if self.mode == "sparse":
            hits = self.sparse.retrieve(
                tenant_id, question, min(s.sparse_top_k, top_k), filters=self.filters
            )
            counts = {"sparse": len(hits)}
        elif self.dense is None:
            raise ValueError("Dense retrieval unavailable")
        elif self.mode == "dense":
            hits = self.dense.retrieve(tenant_id, question, top_k, filters=self.filters)
            counts = {"dense": len(hits)}
        else:
            hybrid = HybridRetriever(
                self.dense,
                self.sparse,
                self.filters,
                s.dense_top_k,
                s.sparse_top_k,
                s.rrf_k,
            )
            if self.mode == "hybrid_rerank" and self.reranker is not None:
                ranked = RerankedRetriever(hybrid, self.reranker, s)
                hits = ranked.retrieve(tenant_id, question, top_k)
                status = ranked.status
            else:
                hits = hybrid.retrieve(tenant_id, question, s.fused_top_k)[:top_k]
            counts = hybrid.counts
        if any(
            h.chunk.tenant_id != tenant_id or not self.filters.matches(h.chunk)
            for h in hits
        ):
            raise ValueError("Unexpected retrieval scope")
        self.debug = RetrievalDebug(
            mode=self.mode,
            candidate_counts=counts,
            elapsed_ms=(perf_counter() - start) * 1000,
            reranker_status=status,
            hits=[
                RankedChunk(
                    chunk_id=h.chunk.chunk_id,
                    rank=h.rank,
                    dense_rank=h.dense_rank,
                    bm25_rank=h.bm25_rank,
                    rrf_rank=h.rrf_rank,
                    rrf_score=h.rrf_score,
                    reranker_score=h.score if status == "reranked" else None,
                )
                for h in hits
            ],
        )
        return hits
