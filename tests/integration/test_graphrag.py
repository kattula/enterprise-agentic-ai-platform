import os
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import pytest
from neo4j.exceptions import ServiceUnavailable
from qdrant_client import QdrantClient

from enterprise_agentic_ai_platform.api.app import build_ingestion_pipeline
from enterprise_agentic_ai_platform.core.config import Settings, get_settings
from enterprise_agentic_ai_platform.graphrag import (
    EntityLinker,
    GraphRAGService,
    GraphRetriever,
)
from enterprise_agentic_ai_platform.ingestion.storage import SQLiteDocumentRepository
from enterprise_agentic_ai_platform.knowledge_graph.extractor import (
    RuleBasedKnowledgeGraphExtractor,
)
from enterprise_agentic_ai_platform.knowledge_graph.neo4j_repository import (
    Neo4jGraphRepository,
)
from enterprise_agentic_ai_platform.knowledge_graph.service import KnowledgeGraphService
from enterprise_agentic_ai_platform.retrieval.indexer import index_completed
from enterprise_agentic_ai_platform.retrieval.vector import QdrantRetriever
from tests.unit.graphrag import QUERY, TEXT, repository

from .test_vectors import Vectors


@pytest.mark.parametrize(
    "live",
    [
        False,
        pytest.param(
            True,
            marks=pytest.mark.skipif(
                os.getenv("RUN_NEO4J_TESTS") != "1", reason="Local Neo4j opt-in"
            ),
        ),
    ],
)
def test_graphrag(tmp_path: Path, live: bool) -> None:
    tenant = str(uuid4())
    settings = Settings(_env_file=None, ingestion_data_dir=tmp_path)
    pipeline = build_ingestion_pipeline(settings)
    pipeline.ingest(
        tenant_id=tenant,
        filename="seed.txt",
        content_type="text/plain",
        content=TEXT.encode(),
    )
    assert isinstance(pipeline.repository, SQLiteDocumentRepository)
    with closing(QdrantClient(":memory:")) as client:
        index_completed(pipeline.repository, client, Vectors(), settings, tenant)
        vector = QdrantRetriever(client, Vectors(), settings)
        chunk = vector.retrieve(tenant, QUERY, 1)[0].chunk
        if live:
            config = get_settings()
            if not config.neo4j_password:
                pytest.skip("Missing NEO4J_PASSWORD")
            repo = Neo4jGraphRepository(config)
        else:
            repo = repository(tenant, chunk.chunk_id)
        with closing(repo):
            if live:
                try:
                    repo.driver.verify_connectivity()
                except ServiceUnavailable:
                    pytest.skip("Neo4j unavailable")
            try:
                if live:
                    KnowledgeGraphService(
                        RuleBasedKnowledgeGraphExtractor(), repo
                    ).ingest_text(chunk.text, tenant, chunk.chunk_id)
                service = GraphRAGService(
                    EntityLinker(repo), vector, GraphRetriever(repo)
                )
                result = service.query(QUERY, tenant)
                assert result.trace.graph_paths[0].hop_count == 3
                assert result.fused_evidence[0].score == 2 / 61
                assert chunk.chunk_id in result.context and "HOSTS" in result.context
                if live:
                    assert not service.query(QUERY, tenant, max_hops=2).graph_evidence
            finally:
                if live:
                    repo.driver.execute_query(
                        "MATCH (n:Entity {tenant_id:$tenant_id}) DETACH DELETE n",
                        tenant_id=tenant,
                        database_=repo.database,
                    )
