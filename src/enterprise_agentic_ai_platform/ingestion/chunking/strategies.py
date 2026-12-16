import re
from bisect import bisect_left, bisect_right

from .base import BaseChunker, Chunk
from .config import ChunkingConfig

SENTENCE_PATTERN = re.compile(r"(?<=[.!?])\s+|\n{2,}")

HEADING_PATTERN = re.compile(
    r"^[ \t]{0,3}#{1,6}[ \t]+(?P<title>[^\n]+)",
    re.MULTILINE,
)


def boundaries(text: str, pattern: str) -> list[int]:
    return [match.end() for match in re.finditer(pattern, text)]


def last_boundary(
    positions: list[int],
    lower: int,
    upper: int,
) -> int | None:
    index = bisect_right(positions, upper) - 1

    if index >= 0 and positions[index] >= lower:
        return positions[index]

    return None


# Strategy 1: Fixed-size chunking


class FixedSizeChunker(BaseChunker):
    def split(self, text: str) -> list[Chunk]:
        chunks: list[Chunk] = []
        start = 0

        while start < len(text):
            end = min(
                start + self.config.chunk_size,
                len(text),
            )

            self._append_chunk(chunks, text, start, end)

            if end == len(text):
                break

            start = end - self.config.overlap

        return chunks


def fixed_split(
    text: str,
    chunk_size: int = 1000,
    overlap: int = 150,
) -> list[Chunk]:
    config = ChunkingConfig(
        strategy="fixed",
        chunk_size=chunk_size,
        overlap=overlap,
        min_chunk_size=min(100, chunk_size),
    )

    return FixedSizeChunker(config).split(text)


# Strategy 2: Recursive boundary-aware chunking


class RecursiveChunker(BaseChunker):
    def split(self, text: str) -> list[Chunk]:
        chunks: list[Chunk] = []

        boundary_levels = [
            boundaries(text, r"\n[ \t]*\n+"),
            boundaries(text, r"\n"),
            [match.end() for match in SENTENCE_PATTERN.finditer(text)],
            boundaries(text, r"\s+"),
        ]

        start = 0
        size = self.config.chunk_size
        overlap = self.config.overlap

        while start < len(text):
            hard_end = min(start + size, len(text))
            end = hard_end

            if hard_end < len(text):
                lower = start + max(
                    self.config.min_chunk_size,
                    overlap + 1,
                    size // 2,
                )

                for positions in boundary_levels:
                    candidate = last_boundary(
                        positions,
                        lower,
                        hard_end,
                    )

                    if candidate is not None:
                        end = candidate
                        break

            self._append_chunk(chunks, text, start, end)

            if end == len(text):
                break

            start = max(start + 1, end - overlap)

        return chunks


# Strategy 3: Sentence-based chunking


class SentenceChunker(BaseChunker):
    def split(self, text: str) -> list[Chunk]:
        chunks: list[Chunk] = []

        sentence_ends = [match.end() for match in SENTENCE_PATTERN.finditer(text)]

        word_ends = boundaries(text, r"\s+")

        start = 0
        size = self.config.chunk_size
        overlap = self.config.overlap

        while start < len(text):
            hard_end = min(start + size, len(text))
            end = hard_end
            natural_end = False

            if hard_end < len(text):
                candidate = last_boundary(
                    sentence_ends,
                    start + 1,
                    hard_end,
                )

                if candidate is not None:
                    end = candidate
                    natural_end = True
                else:
                    candidate = last_boundary(
                        word_ends,
                        start + max(1, size // 2),
                        hard_end,
                    )

                    if candidate is not None:
                        end = candidate

            self._append_chunk(chunks, text, start, end)

            if end == len(text):
                break

            if natural_end:
                target = max(
                    start + 1,
                    end - overlap,
                )

                index = bisect_left(
                    sentence_ends,
                    target,
                )

                if index < len(sentence_ends) and sentence_ends[index] < end:
                    start = sentence_ends[index]
                else:
                    start = end
            else:
                start = max(start + 1, end - overlap)

        return chunks


# Strategy 4: Section-based chunking


def section_ranges(
    text: str,
) -> list[tuple[int, int, str | None]]:
    headings = list(HEADING_PATTERN.finditer(text))

    if not headings:
        return [(0, len(text), None)] if text else []

    ranges: list[tuple[int, int, str | None]] = []

    if headings[0].start() > 0:
        ranges.append((0, headings[0].start(), None))

    for index, heading in enumerate(headings):
        start = heading.start()

        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)

        ranges.append(
            (
                start,
                end,
                heading.group("title").strip(),
            )
        )

    return ranges


class SectionChunker(BaseChunker):
    def split(self, text: str) -> list[Chunk]:
        chunks: list[Chunk] = []

        recursive = RecursiveChunker(self.config)

        for start, end, _ in section_ranges(text):
            section_text = text[start:end]

            for _, local_start, local_end in recursive.split(section_text):
                self._append_chunk(
                    chunks,
                    text,
                    start + local_start,
                    start + local_end,
                )

        return chunks
