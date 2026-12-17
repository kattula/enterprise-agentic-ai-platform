import os
from pathlib import Path
from uuid import uuid4

import pytest
from qdrant_client import QdrantClient, models

from enterprise_agentic_ai_platform.api.app import build_ingestion_pipeline
from enterprise_agentic_ai_platform.core.config import Settings
from enterprise_agentic_ai_platform.ingestion.storage import SQLiteDocumentRepository
from enterprise_agentic_ai_platform.retrieval.bm25 import BM25Retriever
from enterprise_agentic_ai_platform.retrieval.hybrid import HybridRetriever
from enterprise_agentic_ai_platform.retrieval.indexer import index_completed
from enterprise_agentic_ai_platform.retrieval.vector import (
    Filters,
    QdrantRetriever,
    ensure_collection,
)


class Vectors:
    dimension = 384

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        assert len(texts) == 1
        return [self.embed_query(texts[0])]

    def embed_query(self, query: str) -> list[float]:
        return [1.0] + [0.0] * 383


def test_index(tmp_path: Path) -> None:
    s = Settings(
        _env_file=None,
        ingestion_data_dir=tmp_path,
        embedding_batch_size=1,
        qdrant_collection=f"test_{uuid4().hex}",
    )
    pipeline = build_ingestion_pipeline(s)
    repo = pipeline.repository
    assert isinstance(repo, SQLiteDocumentRepository)
    url = os.getenv("TEST_QDRANT_URL")
    client = QdrantClient(url=url) if url else QdrantClient(":memory:")
    for tenant in ("a", "b"):
        for content in (b"First", b"Second"):
            pipeline.ingest(
                tenant_id=tenant,
                filename="a.txt",
                content_type="text/plain",
                content=content,
            )
        for _ in range(2):
            assert index_completed(repo, client, Vectors(), s, tenant) == 2
    assert client.count(s.qdrant_collection).count == 4
    retriever = QdrantRetriever(client, Vectors(), s)
    hits = retriever.retrieve("a", "First", 5)
    assert len(hits) == 2
    target = next(h.chunk for h in hits if h.chunk.text == "Second")
    assert (
        repo.cached_tokens("a", 1, [target.chunk_id])[target.chunk_id][1]
        == '["second"]'
    )
    assert not repo.cached_tokens("b", 1, [target.chunk_id])
    assert not repo.cached_tokens("a", 2, [target.chunk_id])
    hybrid = HybridRetriever(
        retriever,
        BM25Retriever(repo),
        Filters(document_id=target.document_id),
        dense_k=1,
        bm25_k=1,
    )
    combined = hybrid.retrieve("a", "Second")
    assert len(combined) == 1 and combined[0].chunk == target
    assert combined[0].score == 2 / 61
    assert all(h.chunk.tenant_id == "a" for h in hits)
    assert not retriever.retrieve("other", "First", 5)
    with pytest.raises(ValueError):
        retriever.retrieve("", "First", 1)
    with pytest.raises(ValueError):
        retriever.retrieve("a", "First", 0)
    client.close()


@pytest.mark.parametrize(
    ("size", "distance"), [(3, models.Distance.COSINE), (384, models.Distance.DOT)]
)
def test_mismatch(size: int, distance: models.Distance) -> None:
    client = QdrantClient(":memory:")
    client.create_collection(
        "wrong", vectors_config=models.VectorParams(size=size, distance=distance)
    )
    with pytest.raises(ValueError):
        ensure_collection(client, "wrong")
    client.close()
