from unittest.mock import create_autospec
from uuid import uuid4

import pytest
from pydantic import ValidationError

from enterprise_agentic_ai_platform.ingestion.models import Chunk, ChunkingStrategy
from enterprise_agentic_ai_platform.knowledge_graph.contracts import (
    GraphRepository,
    KnowledgeGraphExtractor,
)
from enterprise_agentic_ai_platform.knowledge_graph.extractor import (
    RuleBasedKnowledgeGraphExtractor,
)
from enterprise_agentic_ai_platform.knowledge_graph.models import Entity, GraphDocument
from enterprise_agentic_ai_platform.knowledge_graph.service import KnowledgeGraphService

TEXT = (
    "Acme Bank uses Qdrant for vector search. Qdrant runs on Docker. "
    "Acme Bank deploys RAG on Azure."
)
extractor = RuleBasedKnowledgeGraphExtractor()


def test_rules_and_provenance() -> None:
    graph = extractor.extract(TEXT + " Acme Bank uses Qdrant.", "t", "c")
    names = {n.id: n.name for n in graph.entities}
    assert set(names.values()) == {
        "Acme Bank",
        "Qdrant",
        "Vector Search",
        "Docker",
        "RAG",
        "Azure",
    }
    assert [
        (names[r.source_entity_id], r.type, names[r.target_entity_id])
        for r in graph.relationships
    ] == [
        ("Acme Bank", "USES", "Qdrant"),
        ("Qdrant", "RUNS_ON", "Docker"),
        ("Acme Bank", "DEPLOYS", "RAG"),
        ("RAG", "RUNS_ON", "Azure"),
    ]
    for fact in [*graph.entities, *graph.relationships]:
        assert fact.tenant_id == "t"
        assert fact.source_chunk_ids == ["c"]


def test_identity() -> None:
    a = extractor.extract(TEXT, "t", "c")
    b = extractor.extract(TEXT.upper(), "t", "other")
    assert [e.id for e in a.entities] == [e.id for e in b.entities]
    assert [r.id for r in a.relationships] == [r.id for r in b.relationships]
    assert (
        Entity(
            name=" acme  BANK ",
            type="ORGANIZATION",
            tenant_id="t",
            source_chunk_ids=["x"],
        ).id
        == a.entities[0].id
    )
    other = extractor.extract(TEXT, "other", "c")
    assert other.entities[0].id != a.entities[0].id
    assert other.relationships[0].id != a.relationships[0].id


def test_custom_and_empty() -> None:
    custom = RuleBasedKnowledgeGraphExtractor({"A+B": "PRODUCT"})
    assert len(custom.extract("a+b A+B", "t", "c").entities) == 1
    for text in ("", "Qdrant", "A+BC"):
        assert custom.extract(text, "t", "c") == GraphDocument(
            tenant_id="t", entities=[], relationships=[]
        )


def test_validation() -> None:
    graph = extractor.extract(TEXT, "t", "c")
    for nodes in (
        graph.entities[1:],
        graph.entities * 2,
        extractor.extract(TEXT, "x", "c").entities,
    ):
        with pytest.raises(ValidationError):
            GraphDocument(
                tenant_id="t", entities=nodes, relationships=graph.relationships
            )


def test_service() -> None:
    repo = create_autospec(GraphRepository, instance=True)
    service = KnowledgeGraphService(extractor, repo)
    chunk = Chunk(
        document_id=uuid4(),
        tenant_id="t",
        text=TEXT,
        chunk_index=0,
        block_index=0,
        start_char=0,
        end_char=len(TEXT),
        strategy=ChunkingStrategy.FIXED,
    )
    stats = service.ingest_chunk(chunk)
    assert (stats.entities, stats.relationships) == (6, 4)
    repo.upsert_graph.assert_called_once_with(
        extractor.extract(TEXT, "t", str(chunk.chunk_id))
    )
    service.get_neighbors("t", "a", 2)
    repo.get_neighbors.assert_called_once_with("t", "a", 2)
    service.find_paths("t", "a", "b", 2, 5)
    repo.find_paths.assert_called_once_with("t", "a", "b", 2, 5)


def test_wrong_tenant_rejected_before_write() -> None:
    repo = create_autospec(GraphRepository, instance=True)
    fake = create_autospec(KnowledgeGraphExtractor, instance=True)
    fake.extract.return_value = extractor.extract(TEXT, "other", "c")
    with pytest.raises(ValueError, match="tenant"):
        KnowledgeGraphService(fake, repo).ingest_text(TEXT, "t", "c")
    repo.upsert_graph.assert_not_called()
