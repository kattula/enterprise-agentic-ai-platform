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

URL = "/api/v1/query"
HEADERS = {"X-Tenant-ID": "demo"}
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
        assert c.post(URL, json=BODY).status_code == 422
        for body in (
            {"question": " "},
            {**BODY, "tenant_id": "x"},
            {**BODY, "top_k": 0},
            {**BODY, "top_k": 21},
            {**BODY, "top_k": True},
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
        assert c.post(URL, headers=HEADERS, json=BODY).status_code == 403
        assert c.get("/api/v1/documents", headers=HEADERS).status_code == 403
