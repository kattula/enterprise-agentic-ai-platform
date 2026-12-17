from qdrant_client import QdrantClient

from enterprise_agentic_ai_platform.core.config import get_settings
from enterprise_agentic_ai_platform.retrieval.vector import ensure_collection


def main() -> None:
    settings = get_settings()
    client = QdrantClient(url=settings.qdrant_url)

    try:
        ensure_collection(client, settings.qdrant_collection)

        print(f"Collection ready: {settings.qdrant_collection}")
        print("Dimension: 384")
        print("Distance: COSINE")
        print("Tenant index: KEYWORD")
    finally:
        client.close()


if __name__ == "__main__":
    main()
