from importlib import import_module
from typing import cast

from enterprise_agentic_ai_platform.observability.tracing import operation

MODEL = "BAAI/bge-small-en-v1.5"
PREFIX = "Represent this sentence for searching relevant passages: "


class TokenLimitExceeded(ValueError):
    pass


class SentenceTransformerEmbeddingProvider:
    def __init__(self, model_name: str = MODEL, batch_size: int = 32) -> None:
        # Keep Torch out of ingestion startup.
        self.model = import_module("sentence_transformers").SentenceTransformer(
            model_name, device="cpu"
        )
        self.batch_size = batch_size
        if self.dimension != 384 or self.model.max_seq_length != 512:
            raise ValueError("Unexpected BGE dimension or sequence limit")

    @property
    def dimension(self) -> int:
        return int(self.model.get_embedding_dimension())

    @operation("rag.embed")
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        ids = self.model.tokenizer(texts, truncation=False, verbose=False)["input_ids"]
        if any(len(row) > self.model.max_seq_length for row in ids):
            raise TokenLimitExceeded(
                "BGE input exceeds 512 tokens including special tokens"
            )
        vectors = self.model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return cast(list[list[float]], vectors.tolist())

    def embed_query(self, query: str) -> list[float]:
        return self.embed_documents([PREFIX + query])[0]
