from typing import Protocol


class EmbeddingProvider(Protocol):
    @property
    def dimension(self) -> int: ...

    def embed_documents(
        self,
        texts: list[str],
    ) -> list[list[float]]: ...

    def embed_query(
        self,
        query: str,
    ) -> list[float]: ...
