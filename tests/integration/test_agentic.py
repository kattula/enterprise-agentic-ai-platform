from contextlib import closing
from pathlib import Path

from pytest import MonkeyPatch
from qdrant_client import QdrantClient
from qdrant_client.common import client_warnings

from enterprise_agentic_ai_platform.agentic import AgentService
from enterprise_agentic_ai_platform.api.app import build_ingestion_pipeline
from enterprise_agentic_ai_platform.core.config import Settings
from enterprise_agentic_ai_platform.ingestion.storage import SQLiteDocumentRepository
from enterprise_agentic_ai_platform.retrieval.indexer import index_completed
from enterprise_agentic_ai_platform.retrieval.vector import QdrantRetriever
from tests.integration.test_vectors import Vectors


def test_agent_with_tenant_indexes(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    # Keep local indexing warnings independent of other Qdrant tests.
    monkeypatch.setattr(client_warnings, "SEEN_MESSAGES", set())
    settings = Settings(
        _env_file=None, ingestion_data_dir=tmp_path, embedding_batch_size=1
    )
    pipeline = build_ingestion_pipeline(settings)
    repository = pipeline.repository
    assert isinstance(repository, SQLiteDocumentRepository)
    with closing(QdrantClient(":memory:")) as client:
        for tenant in ("alpha", "beta"):
            pipeline.ingest(
                tenant_id=tenant,
                filename="notes.txt",
                content_type="text/plain",
                content=tenant.encode(),
            )
            assert index_completed(repository, client, Vectors(), settings, tenant) == 1
        service = AgentService(QdrantRetriever(client, Vectors(), settings))
        for tenant in ("alpha", "beta"):
            result = service.run("Find notes", tenant_id=tenant)
            chunk = repository.completed_chunks(tenant, "", 1)[0]
            assert result.answer == f"{tenant} [{chunk.document_id} / {chunk.chunk_id}]"
            assert result.evidence[0].chunk_id == chunk.chunk_id
            assert result.tool_calls == 1 and result.error is None
        assert not service.run("Find notes", tenant_id="other").evidence
