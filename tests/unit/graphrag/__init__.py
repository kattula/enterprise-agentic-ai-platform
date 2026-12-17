from unittest.mock import Mock

from enterprise_agentic_ai_platform.ingestion.storage import ChunkRecord
from enterprise_agentic_ai_platform.knowledge_graph.extractor import (
    RuleBasedKnowledgeGraphExtractor,
)
from enterprise_agentic_ai_platform.knowledge_graph.models import GraphPath
from enterprise_agentic_ai_platform.retrieval.contracts import Hit

QUERY = "How is Acme Bank connected to Enterprise AI Workloads?"
TEXT = "Acme Bank deploys RAG on Azure. Azure hosts enterprise AI workloads."


def repository(tenant: str = "demo", chunk: str = "one") -> Mock:
    graph = RuleBasedKnowledgeGraphExtractor().extract(TEXT, tenant, chunk)
    repo = Mock()
    repo.list_entities.return_value = graph.entities
    repo.evidence_paths.return_value = [
        GraphPath(nodes=graph.entities, relationships=graph.relationships)
    ]
    return repo


def hit(key: str = "one", tenant: str = "demo") -> Hit:
    return Hit(
        ChunkRecord(
            key, "doc", tenant, 0, TEXT, None, None, 0, 0, len(TEXT), "fixed", "1"
        ),
        0.8,
    )
