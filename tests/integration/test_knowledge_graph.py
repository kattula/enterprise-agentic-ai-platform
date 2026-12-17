import os
from contextlib import closing
from uuid import uuid4

import pytest
from neo4j.exceptions import ServiceUnavailable

from enterprise_agentic_ai_platform.core.config import get_settings
from enterprise_agentic_ai_platform.knowledge_graph import queries
from enterprise_agentic_ai_platform.knowledge_graph.extractor import (
    RuleBasedKnowledgeGraphExtractor,
)
from enterprise_agentic_ai_platform.knowledge_graph.neo4j_repository import (
    Neo4jGraphRepository,
)


@pytest.mark.skipif(os.getenv("RUN_NEO4J_TESTS") != "1", reason="Local Neo4j opt-in")
def test_neo4j_graph() -> None:
    settings = get_settings()
    if not settings.neo4j_password:
        pytest.skip("Missing NEO4J_PASSWORD")
    tenant = str(uuid4())
    extract = RuleBasedKnowledgeGraphExtractor().extract
    text = "Acme Bank uses Qdrant. Qdrant runs on Docker."
    graph = extract(text, tenant, "one")
    a, b, c = graph.entities
    with closing(Neo4jGraphRepository(settings)) as repo:
        try:
            repo.driver.verify_connectivity()
        except ServiceUnavailable:
            pytest.skip("Neo4j unavailable")
        repo.initialize_schema()
        try:
            repo.upsert_graph(graph)
            repo.upsert_graph(graph)
            repo.upsert_graph(extract(text, tenant, "two"))
            result = repo.driver.execute_query(
                queries.OVERVIEW, tenant_id=tenant, database_=repo.database
            )
            assert result.records[0].data() == {"entities": 3, "relationships": 2}
            node = repo.get_entity(tenant, a.id)
            assert node and node.source_chunk_ids == ["one", "two"]
            assert repo.get_entity("other", a.id) is None
            assert not repo.get_neighbors("other", a.id)
            assert [n.id for n in repo.get_neighbors(tenant, a.id)] == [b.id]
            assert not repo.find_paths(tenant, a.id, c.id, 1)
            assert not repo.find_paths("other", a.id, c.id)
            assert [n.id for n in repo.find_paths(tenant, a.id, c.id)[0]] == [
                a.id,
                b.id,
                c.id,
            ]
        finally:
            repo.driver.execute_query(
                "MATCH (n:Entity {tenant_id:$tenant_id}) DETACH DELETE n",
                tenant_id=tenant,
                database_=repo.database,
            )
