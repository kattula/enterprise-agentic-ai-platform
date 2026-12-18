from dataclasses import dataclass

from qdrant_client import QdrantClient, models

from ..core.config import Settings
from ..embeddings.contracts import EmbeddingProvider
from ..ingestion.storage import ChunkRecord
from .contracts import NO_FILTERS, validate_request
from .contracts import Filters as Filters
from .contracts import Hit as Hit
from .contracts import Retriever as Retriever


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


@dataclass
class QdrantRetriever:
    client: QdrantClient
    embeddings: EmbeddingProvider
    settings: Settings

    def retrieve(
        self,
        tenant_id: str,
        question: str,
        top_k: int = 20,
        *,
        filters: Filters = NO_FILTERS,
    ) -> list[Hit]:
        validate_request(tenant_id, top_k)
        if not question.strip():
            return []
        collection = self.settings.qdrant_collection
        validate_collection(self.client, collection)
        conditions = dict(
            filters.model_dump(exclude_none=True),
            tenant_id=tenant_id,
            embedding_model=self.settings.embedding_model,
        )
        result = self.client.query_points(
            collection,
            query=self.embeddings.embed_query(question),
            query_filter=models.Filter(
                must=[
                    models.FieldCondition(key=key, match=models.MatchValue(value=value))
                    for key, value in conditions.items()
                ]
            ),
            limit=top_k,
            score_threshold=self.settings.rag_min_score,
            with_payload=True,
            with_vectors=False,
        )
        hits: list[Hit] = []
        seen: set[str] = set()
        for point in sorted(
            result.points,
            key=lambda p: (-p.score, (p.payload or {}).get("chunk_id", "")),
        ):
            payload = dict(point.payload or {})
            if any(payload.get(k) != v for k, v in conditions.items()):
                raise ValueError("Unexpected retrieval payload")
            del payload["embedding_model"]
            chunk = ChunkRecord(**payload)
            if chunk.chunk_id not in seen:
                seen.add(chunk.chunk_id)
                rank = len(hits) + 1
                hits.append(
                    Hit(
                        chunk,
                        point.score,
                        rank,
                        dense_rank=rank,
                        dense_score=point.score,
                    )
                )
        return hits


def configured_client(settings: Settings) -> QdrantClient:
    return QdrantClient(
        url=settings.qdrant_url, timeout=settings.qdrant_timeout_seconds
    )
