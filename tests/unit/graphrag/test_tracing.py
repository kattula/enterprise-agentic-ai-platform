from unittest.mock import Mock

from enterprise_agentic_ai_platform.graphrag import (
    EntityLinker,
    GraphRAGService,
    GraphRetriever,
)

from . import QUERY, hit, repository


def test_trace() -> None:
    repo = repository()
    path = repo.evidence_paths.return_value[0]
    path.relationships[1].source_chunk_ids[:] = ["two"]
    vector = Mock()
    vector.retrieve.return_value = [hit("three")]
    result = GraphRAGService(EntityLinker(repo), vector, GraphRetriever(repo)).query(
        QUERY, "demo"
    )
    trace = result.trace
    assert trace.query == QUERY and trace.elapsed_ms >= 0
    assert [e.name for e in trace.linked_entities] == [
        "Acme Bank",
        "Enterprise AI Workloads",
    ]
    assert trace.vector_result_count == trace.graph_result_count == 1
    assert trace.fused_result_count == 3
    assert trace.graph_paths[0].hop_count == 3
    assert trace.graph_paths[0].relationships[1].source_chunk_ids == ["two"]
    assert set(trace.source_chunk_ids) == {"one", "two", "three"}
    assert "source_chunk_ids=one,two" in result.context
