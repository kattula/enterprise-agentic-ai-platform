import argparse
from contextlib import closing

from qdrant_client import QdrantClient

from enterprise_agentic_ai_platform.core.config import get_settings
from enterprise_agentic_ai_platform.embeddings.sentence_transformer import (
    SentenceTransformerEmbeddingProvider,
)
from enterprise_agentic_ai_platform.ingestion.storage import SQLiteDocumentRepository
from enterprise_agentic_ai_platform.retrieval.indexer import index_completed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenant", required=True)
    args = parser.parse_args()
    s = get_settings()
    db = s.ingestion_data_dir / "ingestion.db"
    if not db.is_file():
        parser.error("Missing ingestion.db. Upload documents first.")
    with closing(
        QdrantClient(url=s.qdrant_url, timeout=s.qdrant_timeout_seconds)
    ) as client:
        count = index_completed(
            SQLiteDocumentRepository(db),
            client,
            SentenceTransformerEmbeddingProvider(
                s.embedding_model, s.embedding_batch_size
            ),
            s,
            args.tenant,
        )
        print(f"Upserted {count} chunks and refreshed BM25 tokens")


if __name__ == "__main__":
    main()
