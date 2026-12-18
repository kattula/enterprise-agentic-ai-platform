from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from qdrant_client.http.exceptions import ResponseHandlingException

from enterprise_agentic_ai_platform.api.app import create_app
from enterprise_agentic_ai_platform.core.config import Settings
from enterprise_agentic_ai_platform.embeddings.sentence_transformer import (
    TokenLimitExceeded,
)
from enterprise_agentic_ai_platform.ingestion.storage import ChunkRecord
from enterprise_agentic_ai_platform.retrieval.vector import Hit
from tests.tokens import headers

URL = "/api/v1/query"
HEADERS = headers("demo")
BODY = {"question": "target?"}
MODULE = "enterprise_agentic_ai_platform.api.routes.query"


def test_query(tmp_path: Path) -> None:
    s = Settings(
        _env_file=None,
        ingestion_data_dir=tmp_path,
        environment="testing",
        llm_provider="fake",
    )
    with (
        TestClient(create_app(s)) as c,
        patch(MODULE + ".QdrantClient"),
        patch(MODULE + ".embeddings"),
        patch(MODULE + ".QdrantRetriever.retrieve") as retrieve,
    ):
        assert c.post(URL, json=BODY).status_code == 401
        for body in (
            {"question": " "},
            {**BODY, "tenant_id": "x"},
            {**BODY, "top_k": 0},
            {**BODY, "top_k": 21},
            {**BODY, "top_k": True},
            {**BODY, "retrieval_mode": "unknown"},
            {**BODY, "filters": {"tenant_id": "other"}},
        ):
            assert c.post(URL, headers=HEADERS, json=body).status_code == 422
        retrieve.assert_not_called()
        retrieve.return_value = []
        assert c.post(URL, headers=HEADERS, json=BODY).json()["citations"] == []
        retrieve.return_value = [
            Hit(
                ChunkRecord("c", "d", "demo", 0, "42%", 2, None, 0, 0, 3, "fixed", "1"),
                0.9,
            )
        ]
        result = c.post(URL, headers=HEADERS, json=BODY).json()
        assert set(result) == {"answer", "citations"}
        assert result["citations"][0]["score"] == 0.9
        assert retrieve.call_args.args == ("demo", "target?", 5)
        assert result["answer"] == "42%" and result["citations"][0]["page_number"] == 2
        for error, status in [
            (TokenLimitExceeded(), 422),
            (RuntimeError("private"), 503),
            (ResponseHandlingException(httpx.ReadTimeout("private")), 504),
        ]:
            retrieve.side_effect = error
            response = c.post(URL, headers=HEADERS, json=BODY)
            assert response.status_code == status and "private" not in response.text
            assert (
                response.headers["X-Request-ID"]
                == response.json()["error"]["request_id"]
            )
        retrieve.side_effect = None
        with patch(MODULE + ".FakeProvider.generate") as generate:
            generate.side_effect = TimeoutError()
            assert c.post(URL, headers=HEADERS, json=BODY).status_code == 504
            generate.side_effect = RuntimeError()
            assert c.post(URL, headers=HEADERS, json=BODY).status_code == 502


def test_production(tmp_path: Path) -> None:
    with TestClient(
        create_app(
            Settings(
                _env_file=None, environment="production", ingestion_data_dir=tmp_path
            )
        )
    ) as c:
        assert (
            c.post(URL, headers={"X-Tenant-ID": "demo"}, json=BODY).status_code == 401
        )
        assert (
            c.get("/api/v1/documents", headers={"X-Tenant-ID": "demo"}).status_code
            == 401
        )


def test_reranked_query(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        ingestion_data_dir=tmp_path,
        environment="testing",
        llm_provider="fake",
        reranker_enabled=True,
        retrieval_mode="hybrid_rerank",
        reranker_fallback=True,
    )
    with (
        TestClient(create_app(settings)) as client,
        patch(MODULE + ".QdrantClient"),
        patch(MODULE + ".embeddings"),
        patch(MODULE + ".QdrantRetriever.retrieve") as retrieve,
        patch(
            "enterprise_agentic_ai_platform.retrieval.reranker.import_module"
        ) as load,
    ):
        retrieve.return_value = [
            Hit(
                ChunkRecord(key, "d", "demo", 0, key, 2, None, 0, 0, 1, "fixed", "1"),
                score,
            )
            for key, score in [("a", 0.9), ("b", 0.7)]
        ]
        predict = load.return_value.CrossEncoder.return_value.predict
        predict.side_effect = [[-3, 4], RuntimeError("private")]
        response = client.post(
            URL, headers=HEADERS, json={**BODY, "top_k": 1, "retrieval_debug": True}
        )
        assert response.headers["X-Reranker-Status"] == "reranked"
        debug = response.json()["retrieval_debug"]
        assert debug["candidate_counts"] == {"dense": 2, "sparse": 0, "fused": 2}
        assert debug["hits"][0]["rrf_rank"] == 2
        assert debug["hits"][0]["reranker_score"] == 4
        assert debug["hits"][0]["dense_rank"] == 2
        citation = response.json()["citations"][0]
        assert citation["chunk_id"] == "b" and citation["score"] == 4
        response = client.post(URL, headers=HEADERS, json=BODY)
        assert response.headers["X-Reranker-Status"] == "fallback"
        assert response.json()["citations"][0]["chunk_id"] == "a"
        assert "private" not in response.text


def test_sparse_and_hybrid_modes(tmp_path: Path) -> None:
    s = Settings(
        _env_file=None,
        environment="testing",
        ingestion_data_dir=tmp_path,
        llm_provider="fake",
        dense_top_k=3,
        sparse_top_k=2,
        fused_top_k=1,
        rrf_k=10,
    )
    app = create_app(s)
    with (
        TestClient(app) as client,
        patch(MODULE + ".QdrantClient") as qdrant,
        patch(MODULE + ".embeddings") as embed,
    ):
        pipeline = app.state.ingestion_pipeline
        for tenant in ("demo", "other"):
            pipeline.ingest(
                tenant_id=tenant,
                filename="a.txt",
                content_type="text/plain",
                content=f"target private-{tenant}".encode(),
            )
        chunk = pipeline.repository.completed_chunks("demo", "", 1)[0]
        body = {**BODY, "retrieval_mode": "sparse", "retrieval_debug": True}
        result = client.post(URL, headers=HEADERS, json=body).json()
        debug = result["retrieval_debug"]
        assert debug["candidate_counts"] == {"sparse": 1}
        assert debug["hits"][0]["chunk_id"] == chunk.chunk_id
        assert debug["hits"][0]["bm25_rank"] == 1
        assert debug["elapsed_ms"] >= 0 and "private" not in str(debug)
        assert "private-other" not in str(result)
        empty = client.post(
            URL, headers=HEADERS, json={**body, "filters": {"document_id": "other"}}
        ).json()
        assert empty["citations"] == [] and empty["retrieval_debug"]["hits"] == []
        qdrant.assert_not_called()
        embed.assert_not_called()
        with patch(
            MODULE + ".QdrantRetriever.retrieve", return_value=[Hit(chunk, 0.7)]
        ) as dense:
            result = client.post(
                URL, headers=HEADERS, json={**body, "retrieval_mode": "hybrid"}
            ).json()
            assert dense.call_args.args[-1] == 3
            debug = result["retrieval_debug"]
            assert debug["mode"] == "hybrid"
            assert debug["hits"][0]["rrf_score"] == 2 / 11
            assert debug["candidate_counts"] == {"dense": 1, "sparse": 1, "fused": 1}
