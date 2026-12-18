from contextlib import closing
from pprint import pprint
from typing import TYPE_CHECKING

from neo4j.exceptions import DriverError, Neo4jError

from enterprise_agentic_ai_platform.core.config import get_settings
from enterprise_agentic_ai_platform.embeddings.sentence_transformer import (
    SentenceTransformerEmbeddingProvider,
)
from enterprise_agentic_ai_platform.graphrag import (
    EntityLinker,
    GraphRAGService,
    GraphRetriever,
)
from enterprise_agentic_ai_platform.knowledge_graph.neo4j_repository import (
    Neo4jGraphRepository,
)
from enterprise_agentic_ai_platform.retrieval.vector import (
    QdrantRetriever,
    configured_client,
)

if TYPE_CHECKING or __package__:
    from scripts.seed_knowledge_graph import TENANT
else:
    from seed_knowledge_graph import TENANT

QUERY = "How is Acme Bank connected to Enterprise AI Workloads?"
EXPECTED = ["Acme Bank", "RAG", "Azure", "Enterprise AI Workloads"]
SEED_ERROR = (
    "Expected Week 7 path unavailable. Check Neo4j and run "
    "scripts/seed_knowledge_graph.py."
)


def main() -> None:
    settings = get_settings()
    print("Query", QUERY)
    with closing(Neo4jGraphRepository(settings)) as repo:
        linker = EntityLinker(repo)
        graph = GraphRetriever(repo)
        linked = linker.link(QUERY, TENANT)
        if not any(
            [n.name for n in item.path.nodes] == EXPECTED
            for item in graph.retrieve(linked, TENANT)
        ):
            raise SystemExit(SEED_ERROR)
        with closing(configured_client(settings)) as client:
            if not client.collection_exists(settings.qdrant_collection):
                raise SystemExit(
                    "Missing Qdrant collection. Run scripts/init_qdrant.py."
                )
            embeddings = SentenceTransformerEmbeddingProvider(
                settings.embedding_model, settings.embedding_batch_size
            )
            service = GraphRAGService(
                linker, QdrantRetriever(client, embeddings, settings), graph
            )
            result = service.query(QUERY, TENANT)
    print("Linked entities", result.trace.linked_entities)
    print("Vector hits", [(h.chunk.chunk_id, h.score) for h in result.vector_hits])
    for item in result.graph_evidence:
        print("Graph path", " -> ".join(n.name for n in item.path.nodes))
        print("Hop count", item.path.hop_count)
        print("Graph evidence", item.text)
        for edge in item.path.relationships:
            print(edge.type, "source_chunk_ids", edge.source_chunk_ids)
    print(
        "Fused evidence",
        [(e.chunk_id, e.evidence_type, e.score) for e in result.fused_evidence],
    )
    print(result.context)
    print("GraphRAG trace")
    pprint(result.trace)


if __name__ == "__main__":
    try:
        main()
    except (DriverError, Neo4jError) as exc:
        raise SystemExit(SEED_ERROR) from exc
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
