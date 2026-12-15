import re
from statistics import mean, median
from time import perf_counter

from enterprise_agentic_ai_platform.ingestion.chunking import (
    ChunkerFactory,
    ChunkingConfig,
    StrategyName,
)

STRATEGIES: tuple[StrategyName, ...] = (
    "fixed",
    "recursive",
    "sentence",
    "section",
)


def create_sample_document() -> str:
    sections = [
        (
            "Environmental Performance",
            "The company reduced carbon emissions. "
            "Renewable energy adoption increased. "
            "Energy consumption was monitored across "
            "all manufacturing facilities.",
        ),
        (
            "Social Responsibility",
            "Employee safety remained a priority. "
            "The organization invested in workforce "
            "development and community engagement.",
        ),
        (
            "Corporate Governance",
            "The audit committee reviewed internal "
            "controls and regulatory compliance. "
            "The board monitored enterprise risks.",
        ),
        (
            "Financial Performance",
            "Revenue increased during the financial year. "
            "Operating expenses remained stable. "
            "The company maintained healthy cash flows.",
        ),
    ]

    return "\n\n".join(
        f"# {heading}\n\n" + "\n\n".join([content] * 30)
        for heading, content in sections
    )


def benchmark(
    text: str,
    strategy: StrategyName,
) -> dict[str, int | float | str]:
    config = ChunkingConfig(
        strategy=strategy,
        chunk_size=1000,
        overlap=150,
        min_chunk_size=100,
    )

    chunker = ChunkerFactory.create(config)

    durations: list[float] = []

    chunks = chunker.split(text)

    for _ in range(5):
        start_time = perf_counter()

        chunks = chunker.split(text)

        durations.append((perf_counter() - start_time) * 1000)

    sizes = [len(chunk) for chunk, _, _ in chunks]

    covered = bytearray(len(text))

    for chunk, start, end in chunks:
        assert chunk == text[start:end]

        covered[start:end] = b"\x01" * (end - start)

    unique_characters = sum(covered)

    repeated_characters = sum(sizes) - unique_characters

    sentence_endings = sum(
        chunk.rstrip().endswith((".", "!", "?")) for chunk, _, _ in chunks
    )

    heading_positions = {
        match.start()
        for match in re.finditer(
            r"^#{1,6}\s+",
            text,
            re.MULTILINE,
        )
    }

    chunk_starts = {start for _, start, _ in chunks}

    heading_alignment = len(heading_positions & chunk_starts)

    return {
        "strategy": strategy,
        "chunks": len(chunks),
        "minimum": min(sizes),
        "maximum": max(sizes),
        "average": round(mean(sizes), 2),
        "median": round(median(sizes), 2),
        "repeated_chars": repeated_characters,
        "overlap_pct": round(
            repeated_characters / len(text) * 100,
            2,
        ),
        "coverage_pct": round(
            unique_characters / len(text) * 100,
            2,
        ),
        "sentence_end_pct": round(
            sentence_endings / len(chunks) * 100,
            2,
        ),
        "heading_start_pct": round(
            heading_alignment / len(heading_positions) * 100,
            2,
        ),
        "time_ms": round(median(durations), 3),
    }


def main() -> None:
    text = create_sample_document()

    print(f"Document size: {len(text)} characters")
    print("Chunk size: 1000")
    print("Overlap: 150")
    print()

    results = [benchmark(text, strategy) for strategy in STRATEGIES]

    for result in results:
        print("=" * 45)

        for key, value in result.items():
            print(f"{key:22}: {value}")

    print("=" * 45)


if __name__ == "__main__":
    main()
