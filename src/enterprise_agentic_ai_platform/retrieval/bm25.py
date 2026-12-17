import json
import re
from dataclasses import dataclass
from hashlib import sha256

from rank_bm25 import BM25Plus  # type: ignore[import-untyped]

from ..ingestion.storage import ChunkRecord, SQLiteDocumentRepository
from .contracts import NO_FILTERS, Filters, Hit, validate_request

TOKEN_VERSION = 1


def tokenize(text: str) -> list[str]:
    """Keep identifiers, versions, paths and language names like C++ intact."""
    return re.findall(r"\w+(?:[./-]\w+)*(?:\+\+|#)?", text.casefold())


def refresh_tokens(
    repository: SQLiteDocumentRepository, tenant_id: str, chunks: list[ChunkRecord]
) -> None:
    repository.cache_tokens(
        tenant_id,
        TOKEN_VERSION,
        [
            (
                c.chunk_id,
                sha256(c.text.encode()).hexdigest(),
                json.dumps(tokenize(c.text)),
            )
            for c in chunks
        ],
    )


@dataclass(frozen=True)
class BM25Retriever:
    repository: SQLiteDocumentRepository

    def retrieve(
        self,
        tenant_id: str,
        question: str,
        top_k: int = 20,
        *,
        filters: Filters = NO_FILTERS,
    ) -> list[Hit]:
        """Refresh from completed chunks for each request, with no shared index."""
        validate_request(tenant_id, top_k)
        terms = tokenize(question)
        if not terms:
            return []
        chunks: dict[str, ChunkRecord] = {}
        tokens: dict[str, list[str]] = {}
        after = ""
        while batch := self.repository.completed_chunks(tenant_id, after, 256):
            cached = self.repository.cached_tokens(
                tenant_id, TOKEN_VERSION, [c.chunk_id for c in batch]
            )
            for chunk in batch:
                if chunk.tenant_id != tenant_id:
                    raise ValueError("Tenant mismatch")
                if filters.matches(chunk):
                    chunks.setdefault(chunk.chunk_id, chunk)
                    record = cached.get(chunk.chunk_id)
                    if record and record[0] == sha256(chunk.text.encode()).hexdigest():
                        tokens[chunk.chunk_id] = json.loads(record[1])
            after = batch[-1].chunk_id
        corpus = [
            tokens[key] if key in tokens else tokenize(chunk.text)
            for key, chunk in chunks.items()
        ]
        if not any(corpus):
            return []
        # Positive IDF even for ubiquitous terms. Zero delta gives misses zero.
        scores = BM25Plus(corpus, delta=0).get_scores(terms)
        matches = [
            (float(score), chunk)
            for chunk, score in zip(chunks.values(), scores, strict=True)
            if score > 0
        ]
        matches.sort(key=lambda pair: (-pair[0], pair[1].chunk_id))
        return [
            Hit(chunk, score, rank, bm25_rank=rank, bm25_score=score)
            for rank, (score, chunk) in enumerate(matches[:top_k], 1)
        ]
