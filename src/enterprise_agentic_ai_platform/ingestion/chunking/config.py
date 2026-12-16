from dataclasses import dataclass
from typing import Literal

StrategyName = Literal[
    "fixed",
    "recursive",
    "sentence",
    "section",
]


@dataclass(frozen=True, slots=True)
class ChunkingConfig:
    strategy: StrategyName = "recursive"
    chunk_size: int = 1000
    overlap: int = 150
    min_chunk_size: int = 100
    max_chunks_per_document: int = 5000

    def __post_init__(self) -> None:
        if self.strategy not in (
            "fixed",
            "recursive",
            "sentence",
            "section",
        ):
            raise ValueError("Unsupported chunking strategy")

        if self.chunk_size <= 0:
            raise ValueError("Chunk size must be positive")

        if not 0 <= self.overlap < self.chunk_size:
            raise ValueError("Overlap must be >= 0 and < chunk size")

        if not 1 <= self.min_chunk_size <= self.chunk_size:
            raise ValueError("Invalid minimum chunk size")

        if self.max_chunks_per_document <= 0:
            raise ValueError("Maximum chunks must be positive")
