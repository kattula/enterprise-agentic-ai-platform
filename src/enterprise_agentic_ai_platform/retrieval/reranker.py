import logging
from dataclasses import dataclass, field, replace
from importlib import import_module
from math import isfinite
from threading import Lock
from typing import Any, Protocol

from enterprise_agentic_ai_platform.observability.tracing import operation

from ..core.config import Settings
from .contracts import Hit, Retriever, validate_request

logger = logging.getLogger(__name__)


class RerankingError(RuntimeError):
    """Model initialization or scoring failed."""


class Reranker(Protocol):
    def rerank(
        self, tenant_id: str, question: str, candidates: list[Hit], top_k: int = 5
    ) -> list[Hit]: ...


class CrossEncoderReranker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = Lock()
        self._model: Any = None

    @operation("rag.rerank")
    def rerank(
        self, tenant_id: str, question: str, candidates: list[Hit], top_k: int = 5
    ) -> list[Hit]:
        validate_request(tenant_id, top_k)
        selected = candidates[: self.settings.reranker_max_candidates]
        if not selected:
            return []
        if not question.strip():
            raise ValueError("Empty question")
        if any(hit.chunk.tenant_id != tenant_id for hit in selected):
            raise ValueError("Tenant mismatch")
        pairs = [(question, hit.chunk.text) for hit in selected]
        try:
            with self._lock:
                if self._model is None:
                    self._model = import_module("sentence_transformers").CrossEncoder(
                        self.settings.reranker_model,
                        device=self.settings.reranker_device,
                        max_length=self.settings.reranker_max_length,
                    )
                predictions = self._model.predict(
                    pairs,
                    batch_size=self.settings.reranker_batch_size,
                    show_progress_bar=False,
                    activation_fn=lambda logits: logits,
                )
                scores = [float(value) for value in predictions]
            if len(scores) != len(selected) or not all(map(isfinite, scores)):
                raise ValueError("Invalid model output")
        except Exception:
            raise RerankingError("Cross-encoder unavailable") from None

        # Stable sort retains fused order for equal logits.
        ordered = sorted(zip(selected, scores, strict=True), key=lambda item: -item[1])
        return [
            replace(hit, score=score, rank=rank, rrf_score=hit.score, rrf_rank=hit.rank)
            for rank, (hit, score) in enumerate(ordered[:top_k], 1)
        ]


@dataclass
class RerankedRetriever:
    """Request-local adapter. Only the model is shared across requests."""

    hybrid: Retriever
    reranker: Reranker | None
    settings: Settings
    status: str = field(init=False, default="disabled")

    def retrieve(self, tenant_id: str, question: str, top_k: int = 5) -> list[Hit]:
        validate_request(tenant_id, top_k)
        if self.reranker is None:
            return self.hybrid.retrieve(tenant_id, question, top_k)
        candidates = self.hybrid.retrieve(
            tenant_id,
            question,
            min(self.settings.fused_top_k, self.settings.reranker_max_candidates),
        )
        if any(hit.chunk.tenant_id != tenant_id for hit in candidates):
            raise ValueError("Unexpected candidate tenant")
        if not candidates:
            self.status = "empty"
            return []
        try:
            hits = self.reranker.rerank(tenant_id, question, candidates, top_k)
        except RerankingError:
            if not self.settings.reranker_fallback:
                logger.error("Cross-encoder unavailable, fallback disabled")
                raise
            logger.warning("Cross-encoder unavailable, falling back to RRF order")
            self.status = "fallback"
            return candidates[:top_k]
        if any(hit.chunk not in [c.chunk for c in candidates] for hit in hits):
            raise ValueError("Unexpected reranked chunk")
        self.status = "reranked"
        return hits
