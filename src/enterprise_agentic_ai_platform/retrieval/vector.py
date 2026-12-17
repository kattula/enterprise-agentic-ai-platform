from dataclasses import dataclass
from typing import Protocol

from qdrant_client import QdrantClient, models

from ..core.config import Settings
from ..embeddings.contracts import EmbeddingProvider
from ..ingestion.storage import ChunkRecord
from ..ingestion.storage.local import validate_tenant_id


def validate_collection(client: QdrantClient, collection: str) -> None:
    info = client.get_collection(collection)
    vectors = info.config.params.vectors
    if (
        not isinstance(vectors, models.VectorParams)
        or vectors.size != 384
        or vectors.distance != models.Distance.COSINE
        or vectors.multivector_config is not None
    ):
        raise ValueError("Expected a single unnamed 384-dimensional cosine vector")
    index = info.payload_schema.get("tenant_id")
    if index and index.data_type != models.PayloadSchemaType.KEYWORD:
        raise ValueError("Tenant index must be keyword")


def ensure_collection(client: QdrantClient, collection: str) -> None:
    if not client.collection_exists(collection):
        client.create_collection(
            collection,
            vectors_config=models.VectorParams(
                size=384, distance=models.Distance.COSINE
            ),
        )
    validate_collection(client, collection)
    client.create_payload_index(
        collection,
        field_name="tenant_id",
        field_schema=models.PayloadSchemaType.KEYWORD,
        wait=True,
    )


@dataclass(frozen=True)
class Hit:
    chunk: ChunkRecord
    score: float


class Retriever(Protocol):
    def retrieve(self, tenant_id: str, question: str, top_k: int) -> list[Hit]: ...


@dataclass
class QdrantRetriever:
    client: QdrantClient
    embeddings: EmbeddingProvider
    settings: Settings

    def retrieve(self, tenant_id: str, question: str, top_k: int) -> list[Hit]:
        validate_tenant_id(tenant_id)
        if not 1 <= top_k <= self.settings.rag_max_top_k:
            raise ValueError("Invalid top k")
        collection = self.settings.qdrant_collection
        validate_collection(self.client, collection)
        result = self.client.query_points(
            collection,
            query=self.embeddings.embed_query(question),
            query_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="tenant_id", match=models.MatchValue(value=tenant_id)
                    ),
                    models.FieldCondition(
                        key="embedding_model",
                        match=models.MatchValue(value=self.settings.embedding_model),
                    ),
                ]
            ),
            limit=top_k,
            score_threshold=self.settings.rag_min_score,
            with_payload=True,
            with_vectors=False,
        )
        hits = []
        for point in result.points:
            payload = dict(point.payload or {})
            if (
                payload.get("tenant_id") != tenant_id
                or payload.pop("embedding_model") != self.settings.embedding_model
            ):
                raise ValueError("Unexpected retrieval payload")
            hits.append(Hit(ChunkRecord(**payload), point.score))
        return hits
