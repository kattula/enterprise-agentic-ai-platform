"""Compare retrieval modes in an isolated, synthetic SQLite and Qdrant dataset."""

import argparse
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from qdrant_client import QdrantClient

from enterprise_agentic_ai_platform.core.config import RetrievalMode, Settings
from enterprise_agentic_ai_platform.embeddings.contracts import EmbeddingProvider
from enterprise_agentic_ai_platform.embeddings.sentence_transformer import (
    SentenceTransformerEmbeddingProvider,
)
from enterprise_agentic_ai_platform.ingestion.storage import (
    ChunkRecord,
    DocumentRecord,
    SQLiteDocumentRepository,
)
from enterprise_agentic_ai_platform.ingestion.storage.contracts import utc_timestamp
from enterprise_agentic_ai_platform.retrieval.bm25 import BM25Retriever, tokenize
from enterprise_agentic_ai_platform.retrieval.contracts import Hit
from enterprise_agentic_ai_platform.retrieval.indexer import index_completed
from enterprise_agentic_ai_platform.retrieval.pipeline import RetrievalPipeline
from enterprise_agentic_ai_platform.retrieval.reranker import (
    CrossEncoderReranker,
    Reranker,
)
from enterprise_agentic_ai_platform.retrieval.vector import QdrantRetriever

TENANT = "week5"
CORPUS = {
    "access": "Restore account access by resetting your password.",
    "error": "HTTP_429 signals rate limiting. Retry with exponential backoff.",
    "router": "ZX-4100 supports encrypted wireless connections.",
    "power": "ZX-4100 battery replacement requires disconnecting power.",
    "payments": "Payments above 5000 require two independent approvals.",
    "network": "ZX-5100 supports wired connections.",
    "returns": "Product returns require a receipt within thirty days.",
}
CASES = [
    ("paraphrase", "Forgotten credentials prevent login", "access"),
    ("technical", "HTTP_429", "error"),
    ("identifier", "ZX-5100", "network"),
    ("mixed", "ZX-4100 changing depleted cells", "power"),
    ("out-of-domain", "Martian volcanology", None),
]
MODES: tuple[RetrievalMode, ...] = ("dense", "sparse", "hybrid", "hybrid_rerank")


def seed(repo: SQLiteDocumentRepository, tenant: str, key: str, text: str) -> None:
    now = utc_timestamp()
    doc = DocumentRecord(
        f"{tenant}-{key}",
        tenant,
        key + ".txt",
        "text/plain",
        sha256(text.encode()).hexdigest(),
        len(text.encode()),
        "synthetic://" + key,
        "received",
        "1",
        "1",
        "{}",
        now,
        now,
    )
    repo.reserve(doc)
    claimed = repo.claim(tenant, doc.document_id)
    chunk = ChunkRecord(
        key, doc.document_id, tenant, 0, text, None, None, 0, 0, len(text), "fixed", "1"
    )
    repo.complete(tenant, doc.document_id, claimed.attempt_count, [chunk])


def concepts(text: str) -> set[str]:
    aliases = {
        "login": "access",
        "credentials": "password",
        "cells": "battery",
        "changing": "replacement",
    }
    return {aliases.get(word, word) for word in tokenize(text)}


class FixtureVectors:
    """Deterministic stand-in for offline wiring checks."""

    dimension = 384

    def embed_query(self, query: str) -> list[float]:
        vector = [0.0] * self.dimension
        for word in concepts(query):
            vector[int(sha256(word.encode()).hexdigest(), 16) % self.dimension] += 1
        return vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]


class FixtureReranker:
    def rerank(
        self, tenant_id: str, question: str, candidates: list[Hit], top_k: int = 5
    ) -> list[Hit]:
        def score(hit: Hit) -> float:
            return float(len(concepts(question) & concepts(hit.chunk.text)))

        ordered = sorted(candidates, key=score, reverse=True)
        return [
            replace(h, rank=i, score=score(h), rrf_rank=h.rank, rrf_score=h.score)
            for i, h in enumerate(ordered[:top_k], 1)
        ]


def compare(path: Path, client: QdrantClient, k: int, real: bool) -> None:
    s = Settings(_env_file=None, ingestion_data_dir=path, rag_min_score=0.2)
    repo = SQLiteDocumentRepository(path / "ingestion.db")
    vectors: EmbeddingProvider
    reranker: Reranker
    if real:
        print("Real models", s.embedding_model, s.reranker_model)
        vectors = SentenceTransformerEmbeddingProvider(
            s.embedding_model, s.embedding_batch_size
        )
        reranker = CrossEncoderReranker(s)
    else:
        print(
            "Offline fixtures: hashed concepts and overlap scores. Wiring check only."
        )
        vectors = FixtureVectors()
        reranker = FixtureReranker()
    for key, text in CORPUS.items():
        seed(repo, TENANT, key, text)
    seed(repo, "other", "decoy", "HTTP_429 ZX-5100 ZX-4100 Martian volcanology")
    for tenant in (TENANT, "other"):
        index_completed(repo, client, vectors, s, tenant)
    dense = QdrantRetriever(client, vectors, s)
    sparse = BM25Retriever(repo)
    totals = {mode: 0 for mode in MODES}
    for category, question, target in CASES:
        print(f"\n{category} | {question} | relevant={target or 'none'}")
        baseline: dict[str, int] = {}
        for mode in MODES:
            pipeline = RetrievalPipeline(s, mode, dense, sparse, reranker)
            hits = pipeline.retrieve(TENANT, question, k)
            debug = pipeline.debug
            ranks = {h.chunk.chunk_id: h.rank for h in hits}
            if mode == "dense":
                baseline = ranks
            if target in ranks:
                totals[mode] += 1
            print(
                f"{mode} {debug.elapsed_ms:.2f}ms counts={debug.candidate_counts} "
                f"status={debug.reranker_status} returned={len(hits)}"
            )
            for h in hits:
                key = h.chunk.chunk_id
                change = str(baseline[key] - h.rank) if key in baseline else "new"
                print(
                    f"  {h.rank} {key} relevant={int(key == target)} "
                    f"delta_vs_dense={change} rrf_rank={h.rrf_rank}"
                )
    n = sum(target is not None for _, _, target in CASES)
    for mode, count in totals.items():
        print(f"{mode} hit@{k}={count}/{n} ({count / n:.0%})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--top-k", type=int, default=5, help="Final results per query (1-20)"
    )
    parser.add_argument(
        "--real-models",
        action="store_true",
        help="Allow BGE and CrossEncoder downloads instead of offline fixtures",
    )
    args = parser.parse_args()
    if not 1 <= args.top_k <= 20:
        parser.error("--top-k must be between 1 and 20")
    with TemporaryDirectory() as folder, closing(QdrantClient(":memory:")) as client:
        compare(Path(folder), client, args.top_k, args.real_models)


if __name__ == "__main__":
    main()
