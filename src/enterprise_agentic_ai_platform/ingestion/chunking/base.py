from abc import ABC, abstractmethod

from .config import ChunkingConfig

Chunk = tuple[str, int, int]


class BaseChunker(ABC):
    def __init__(self, config: ChunkingConfig) -> None:
        self.config = config

    @abstractmethod
    def split(self, text: str) -> list[Chunk]:
        """Split normalized text into source-aligned chunks."""
        raise NotImplementedError

    def _append_chunk(
        self,
        chunks: list[Chunk],
        text: str,
        start: int,
        end: int,
    ) -> None:
        if len(chunks) >= self.config.max_chunks_per_document:
            raise ChunkLimitExceeded("Maximum chunk count exceeded")

        if not 0 <= start < end <= len(text):
            raise ValueError("Invalid chunk offsets")

        if end - start > self.config.chunk_size:
            raise ChunkLimitExceeded("Maximum chunk size exceeded")

        chunks.append((text[start:end], start, end))


class ChunkLimitExceeded(ValueError):
    """Document exceeds the configured chunk limit."""
