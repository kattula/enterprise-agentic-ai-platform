from pydantic import BaseModel

from enterprise_agentic_ai_platform.ingestion.models import Chunk

from .contracts import GraphRepository, KnowledgeGraphExtractor
from .models import Entity, GraphDocument


class ExtractionStats(BaseModel):
    entities: int
    relationships: int


class KnowledgeGraphService:
    def __init__(
        self, extractor: KnowledgeGraphExtractor, repository: GraphRepository
    ) -> None:
        self.extractor = extractor
        self.repository = repository

    def ingest_chunk(self, chunk: Chunk) -> ExtractionStats:
        return self.ingest_text(chunk.text, chunk.tenant_id, str(chunk.chunk_id))

    def ingest_text(self, text: str, tenant_id: str, chunk_id: str) -> ExtractionStats:
        graph = GraphDocument.model_validate(
            self.extractor.extract(text, tenant_id, chunk_id)
        )
        if graph.tenant_id != tenant_id:
            raise ValueError("Unexpected tenant")
        return self.ingest_graph(graph)

    def ingest_graph(self, graph: GraphDocument) -> ExtractionStats:
        self.repository.upsert_graph(graph)
        return ExtractionStats(
            entities=len(graph.entities), relationships=len(graph.relationships)
        )

    def get_neighbors(
        self, tenant_id: str, entity_id: str, limit: int = 20
    ) -> list[Entity]:
        return self.repository.get_neighbors(tenant_id, entity_id, limit)

    def find_paths(
        self,
        tenant_id: str,
        source_entity_id: str,
        target_entity_id: str,
        max_depth: int = 3,
        limit: int = 10,
    ) -> list[list[Entity]]:
        return self.repository.find_paths(
            tenant_id, source_entity_id, target_entity_id, max_depth, limit
        )
