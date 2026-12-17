from unittest.mock import Mock

import pytest

from enterprise_agentic_ai_platform.graphrag import (
    EntityLinker,
    GraphRAGService,
    GraphRetriever,
)

from . import QUERY, hit, repository


def test_query() -> None:
    repo = repository()
    vector = Mock()
    vector.retrieve.return_value = [hit()]
    service = GraphRAGService(EntityLinker(repo), vector, GraphRetriever(repo))
    result = service.query(QUERY, "demo", 5)
    vector.retrieve.assert_called_once_with("demo", QUERY, 5)
    repo.evidence_paths.assert_called_once_with(
        "demo", [e.id for e in result.trace.linked_entities], 3, 5
    )
    assert result.fused_evidence[0].score == 2 / 61
    assert "[both] source_chunk_ids=one" in result.context
    assert "DEPLOYS" in result.context and hit().chunk.text in result.context
    assert not service.query("unknown", "demo").graph_evidence
    repo.evidence_paths.assert_called_once()
    vector.retrieve.return_value = [hit(tenant="other")]
    with pytest.raises(ValueError, match="tenant"):
        service.query(QUERY, "demo")


@pytest.mark.parametrize("depth", [0, 4, -1])
def test_bounds(depth: int) -> None:
    repo = repository()
    with pytest.raises(ValueError, match="max_hops"):
        GraphRetriever(repo).retrieve([], "demo", depth)
    repo.evidence_paths.assert_not_called()


def test_invalid_path() -> None:
    repo = repository()
    linked = EntityLinker(repo).link(QUERY, "demo")
    with pytest.raises(ValueError, match="path"):
        GraphRetriever(repo).retrieve(linked, "demo", 2)
    repo.evidence_paths.return_value = repository("other").evidence_paths.return_value
    with pytest.raises(ValueError, match="tenant"):
        GraphRetriever(repo).retrieve(linked, "demo")
