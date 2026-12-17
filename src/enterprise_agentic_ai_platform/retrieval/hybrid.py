from dataclasses import dataclass, field

from .contracts import CandidateRetriever, Filters, Hit, validate_request
from .rrf import reciprocal_rank_fusion


@dataclass
class HybridRetriever:
    dense: CandidateRetriever
    sparse: CandidateRetriever
    filters: Filters = Filters()
    dense_k: int = 20
    bm25_k: int = 20
    rrf_k: int = 60
    counts: dict[str, int] = field(default_factory=dict, init=False)

    def retrieve(self, tenant_id: str, question: str, top_k: int = 20) -> list[Hit]:
        for limit in (top_k, self.dense_k, self.bm25_k, self.rrf_k):
            validate_request(tenant_id, limit)
        if not question.strip():
            return []

        def candidates(source: CandidateRetriever, limit: int) -> dict[str, Hit]:
            hits = source.retrieve(tenant_id, question, limit, filters=self.filters)
            unique: dict[str, Hit] = {}
            for hit in hits:
                if hit.chunk.tenant_id != tenant_id or not self.filters.matches(
                    hit.chunk
                ):
                    raise ValueError("Unexpected candidate")
                unique.setdefault(hit.chunk.chunk_id, hit)
            return unique

        dense = candidates(self.dense, self.dense_k)
        sparse = candidates(self.sparse, self.bm25_k)
        fused = reciprocal_rank_fusion([list(dense), list(sparse)], self.rrf_k)
        self.counts = {
            "dense": len(dense),
            "sparse": len(sparse),
            "fused": min(len(fused), top_k),
        }
        dense_ranks = {key: i for i, key in enumerate(dense, 1)}
        sparse_ranks = {key: i for i, key in enumerate(sparse, 1)}
        chunks = dense | sparse
        return [
            Hit(
                chunks[key].chunk,
                score,
                rank,
                rrf_score=score,
                rrf_rank=rank,
                dense_rank=dense_ranks.get(key),
                dense_score=dense[key].score if key in dense else None,
                bm25_rank=sparse_ranks.get(key),
                bm25_score=sparse[key].score if key in sparse else None,
            )
            for rank, (key, score) in enumerate(fused[:top_k], 1)
        ]
