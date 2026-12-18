from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass

from enterprise_agentic_ai_platform.observability.tracing import operation

from .base import ChunkLimitExceeded
from .config import ChunkingConfig
from .factory import ChunkerFactory
from .strategies import section_ranges


@dataclass(frozen=True, slots=True)
class SourceBlock:
    block_id: str
    text: str
    page: int | None = None
    section: str | None = None


@dataclass(frozen=True, slots=True)
class ChunkSpan:
    block_id: str
    chunk_index: int
    text: str
    start_offset: int
    end_offset: int
    page: int | None
    section: str | None


@operation("ingestion.chunk")
def chunk_document(
    blocks: Iterable[SourceBlock],
    config: ChunkingConfig | None = None,
) -> list[ChunkSpan]:
    config = config or ChunkingConfig()

    chunker = ChunkerFactory.create(config)

    results: list[ChunkSpan] = []

    for block in blocks:
        ranges = section_ranges(block.text) if config.strategy == "section" else []

        section_starts = [start for start, _, _ in ranges]

        for text, start, end in chunker.split(block.text):
            if len(results) >= config.max_chunks_per_document:
                raise ChunkLimitExceeded("Maximum document chunk count exceeded")

            section = block.section

            if ranges:
                index = bisect_right(section_starts, start) - 1

                if index >= 0:
                    heading = ranges[index][2]

                    if heading is not None:
                        section = heading

            results.append(
                ChunkSpan(
                    block_id=block.block_id,
                    chunk_index=len(results),
                    text=text,
                    start_offset=start,
                    end_offset=end,
                    page=block.page,
                    section=section,
                )
            )

    return results
