from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from enterprise_agentic_ai_platform.ingestion.storage import ChunkRecord
from enterprise_agentic_ai_platform.retrieval.bm25 import BM25Retriever, tokenize
from enterprise_agentic_ai_platform.retrieval.hybrid import HybridRetriever
from enterprise_agentic_ai_platform.retrieval.rrf import reciprocal_rank_fusion
from enterprise_agentic_ai_platform.retrieval.vector import Filters, Hit


def chunk(key: str, text: str = "term", tenant: str = "a") -> ChunkRecord:
    return ChunkRecord(
        key, key, tenant, 0, text, 1, None, 0, 0, len(text), "fixed", "1"
    )


def test_tokenize() -> None:
    assert tokenize("BGE-small-en-v1.5, HTTP_404 3.14 C++ C# /API/v1") == [
        "bge-small-en-v1.5",
        "http_404",
        "3.14",
        "c++",
        "c#",
        "api/v1",
    ]


def test_sparse_refresh_and_ranking() -> None:
    repo = Mock()
    repo.cached_tokens.return_value = {}
    sparse = BM25Retriever(repo)
    assert sparse.retrieve("a", "  ") == []
    repo.completed_chunks.assert_not_called()
    rows = [
        chunk("b"),
        chunk("b"),
        chunk("a"),
        chunk("c", "term term"),
        chunk("d", "other"),
    ]
    repo.completed_chunks.side_effect = [
        [],
        [chunk("a", "!!!")],
        [],
        rows,
        [],
        rows,
        [],
        rows,
        [],
    ]
    assert not sparse.retrieve("a", "term")
    assert not sparse.retrieve("a", "term")
    assert not sparse.retrieve("a", "missing")
    hits = sparse.retrieve("a", "TERM")
    assert [h.chunk.chunk_id for h in hits] == ["c", "a", "b"]
    assert hits[0].score > hits[1].score == hits[2].score > 0
    assert hits[1].bm25_rank == 2
    only = sparse.retrieve("a", "term", 1, filters=Filters(document_id="b"))
    assert len(only) == 1 and only[0].chunk.chunk_id == "b"


def test_concurrent_tenants() -> None:
    repo = Mock()
    repo.cached_tokens.return_value = {}
    repo.completed_chunks.side_effect = lambda tenant, after, limit: (
        [] if after else [chunk("same", tenant=tenant)]
    )
    sparse = BM25Retriever(repo)
    tenants = ["a", "b"] * 20
    with ThreadPoolExecutor(4) as pool:
        results = pool.map(
            lambda t: sparse.retrieve(t, "term")[0].chunk.tenant_id, tenants
        )
        assert list(results) == tenants


def test_rrf() -> None:
    assert reciprocal_rank_fusion([]) == []
    assert reciprocal_rank_fusion([["b", "b", "a"], ["a", "b"]]) == [
        ("a", 1 / 61 + 1 / 62),
        ("b", 1 / 61 + 1 / 62),
    ]
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], 0)


def test_hybrid() -> None:
    dense, sparse = Mock(), Mock()
    filters = Filters(page_number=1)
    hybrid = HybridRetriever(dense, sparse, filters)
    dense.retrieve.return_value = [
        Hit(chunk("b"), 0.9),
        Hit(chunk("b"), 0.8),
        Hit(chunk("a"), 0.6),
    ]
    sparse.retrieve.return_value = [Hit(chunk("a"), 1), Hit(chunk("c"), 0.5)]
    assert hybrid.retrieve("a", " ") == []
    hits = hybrid.retrieve("a", "term", 2)
    for source in (dense, sparse):
        source.retrieve.assert_called_once_with("a", "term", 20, filters=filters)
    assert hits == [
        Hit(chunk("a"), 1 / 61 + 1 / 62, 1, 2, 0.6, 1, 1, 1 / 61 + 1 / 62, 1),
        Hit(chunk("b"), 1 / 61, 2, 1, 0.9, rrf_score=1 / 61, rrf_rank=2),
    ]
    dense.retrieve.return_value = [Hit(chunk("b", tenant="b"), 1)]
    with pytest.raises(ValueError):
        hybrid.retrieve("a", "term")


@pytest.mark.parametrize("limit", [0, -1, True])
def test_invalid_limits(limit: int) -> None:
    with pytest.raises(ValueError):
        BM25Retriever(Mock()).retrieve("a", "term", limit)
    with pytest.raises(ValueError):
        HybridRetriever(Mock(), Mock()).retrieve("a", "term", limit)
