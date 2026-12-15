from .base import BaseChunker
from .config import ChunkingConfig, StrategyName
from .strategies import (
    FixedSizeChunker,
    RecursiveChunker,
    SectionChunker,
    SentenceChunker,
)


class ChunkerFactory:
    _strategies: dict[StrategyName, type[BaseChunker]] = {
        "fixed": FixedSizeChunker,
        "recursive": RecursiveChunker,
        "sentence": SentenceChunker,
        "section": SectionChunker,
    }

    @classmethod
    def create(
        cls,
        config: ChunkingConfig | None = None,
    ) -> BaseChunker:
        config = config or ChunkingConfig()

        chunker_class = cls._strategies.get(config.strategy)

        if chunker_class is None:
            raise ValueError(f"Unsupported strategy: {config.strategy}")

        return chunker_class(config)
