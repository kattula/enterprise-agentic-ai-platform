from contextlib import closing

from enterprise_agentic_ai_platform.core.config import get_settings
from enterprise_agentic_ai_platform.knowledge_graph.extractor import (
    RuleBasedKnowledgeGraphExtractor,
)
from enterprise_agentic_ai_platform.knowledge_graph.neo4j_repository import (
    Neo4jGraphRepository,
)
from enterprise_agentic_ai_platform.knowledge_graph.service import KnowledgeGraphService

TENANT = "portfolio-demo"
TEXT = """Acme Bank uses Qdrant for vector search.
Qdrant runs on Docker.
Acme Bank deploys RAG on Azure.
Azure hosts enterprise AI workloads."""


def main() -> None:
    extractor = RuleBasedKnowledgeGraphExtractor()
    with closing(Neo4jGraphRepository(get_settings())) as repo:
        repo.initialize_schema()
        service = KnowledgeGraphService(extractor, repo)
        graph = extractor.extract(TEXT, TENANT, "demo-1")
        stats = service.ingest_graph(graph)
        print(f"Entities upserted: {stats.entities}")
        print(f"Relationships upserted: {stats.relationships}")
        ids = {e.name: e.id for e in graph.entities}
        print(
            "Acme Bank neighbors:",
            [e.name for e in service.get_neighbors(TENANT, ids["Acme Bank"])],
        )
        for path in service.find_paths(
            TENANT, ids["Acme Bank"], ids["Enterprise AI Workloads"]
        ):
            print(" -> ".join(e.name for e in path))


if __name__ == "__main__":
    main()
