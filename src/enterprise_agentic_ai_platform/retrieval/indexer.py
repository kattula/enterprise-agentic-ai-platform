from dataclasses import asdict
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models

from ..core.config import Settings
from ..embeddings.contracts import EmbeddingProvider
from ..ingestion.storage import SQLiteDocumentRepository
from ..ingestion.storage.local import validate_tenant_id
from .bm25 import refresh_tokens
from .vector import ensure_collection


def create_point_id(
    tenant_id: str,
    document_id: str,
    chunk_id: str,
    embedding_version: str,
) -> str:
    key = f"{tenant_id}:{document_id}:{chunk_id}:{embedding_version}"
    return str(uuid5(NAMESPACE_URL, key))


def index_completed(
    repository: SQLiteDocumentRepository,
    client: QdrantClient,
    embeddings: EmbeddingProvider,
    settings: Settings,
    tenant_id: str,
) -> int:
    validate_tenant_id(tenant_id)
    if embeddings.dimension != settings.embedding_dimension:
        raise ValueError("Embedding dimension mismatch")
    collection = settings.qdrant_collection
    ensure_collection(client, collection)
    after = ""
    count = 0
    while chunks := repository.completed_chunks(
        tenant_id, after, settings.embedding_batch_size
    ):
        vectors = embeddings.embed_documents([chunk.text for chunk in chunks])
        points = [
            models.PointStruct(
                id=create_point_id(
                    tenant_id, c.document_id, c.chunk_id, settings.embedding_model
                ),
                vector=v,
                payload={**asdict(c), "embedding_model": settings.embedding_model},
            )
            for c, v in zip(chunks, vectors, strict=True)
        ]
        client.upsert(collection, points=points, wait=True)
        refresh_tokens(repository, tenant_id, chunks)
        after = chunks[-1].chunk_id
        count += len(points)
    return count
