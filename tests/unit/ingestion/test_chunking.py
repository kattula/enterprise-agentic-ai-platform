import pytest

from enterprise_agentic_ai_platform.ingestion.chunking import (
    ChunkerFactory,
    ChunkingConfig,
    RecursiveChunker,
    SourceBlock,
    StrategyName,
    chunk_document,
    fixed_split,
)

STRATEGIES: tuple[StrategyName, ...] = (
    "fixed",
    "recursive",
    "sentence",
    "section",
)


SAMPLE_TEXT = (
    "# Environmental Performance\n\n"
    "Carbon emissions decreased during the year. "
    "Renewable energy adoption increased.\n\n"
    "# Governance\n\n"
    "The company strengthened its internal controls. "
    "The audit committee reviewed all major risks.\n\n"
    "# Financial Performance\n\n"
    "Revenue increased by twelve percent. "
    "Operating expenses remained stable."
)


def make_config(
    strategy: StrategyName,
) -> ChunkingConfig:
    return ChunkingConfig(
        strategy=strategy,
        chunk_size=80,
        overlap=15,
        min_chunk_size=20,
    )


def test_default_strategy() -> None:
    chunker = ChunkerFactory.create()

    assert isinstance(chunker, RecursiveChunker)


@pytest.mark.parametrize("size", [0, -1, -100])
def test_invalid_chunk_size(size: int) -> None:
    with pytest.raises(ValueError):
        ChunkingConfig(chunk_size=size)


@pytest.mark.parametrize("overlap", [-1, 1000, 1500])
def test_invalid_overlap(overlap: int) -> None:
    with pytest.raises(ValueError):
        ChunkingConfig(overlap=overlap)


def test_invalid_minimum_size() -> None:
    with pytest.raises(ValueError):
        ChunkingConfig(min_chunk_size=1001)


def test_invalid_strategy() -> None:
    with pytest.raises(ValueError):
        ChunkingConfig(
            strategy="invalid"  # type: ignore[arg-type]
        )


def test_invalid_chunk_limit() -> None:
    with pytest.raises(ValueError):
        ChunkingConfig(max_chunks_per_document=0)


def test_fixed_size_expected_output() -> None:
    chunks = fixed_split(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
        chunk_size=10,
        overlap=2,
    )

    assert chunks == [
        ("ABCDEFGHIJ", 0, 10),
        ("IJKLMNOPQR", 8, 18),
        ("QRSTUVWXYZ", 16, 26),
    ]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_empty_text(strategy: StrategyName) -> None:
    chunker = ChunkerFactory.create(make_config(strategy))

    assert chunker.split("") == []


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_short_text(strategy: StrategyName) -> None:
    chunker = ChunkerFactory.create(make_config(strategy))

    text = "Enterprise AI"

    assert chunker.split(text) == [(text, 0, len(text))]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_maximum_chunk_size(
    strategy: StrategyName,
) -> None:
    chunker = ChunkerFactory.create(make_config(strategy))

    chunks = chunker.split(SAMPLE_TEXT)

    assert chunks

    assert all(len(text) <= 80 for text, _, _ in chunks)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_character_offsets(
    strategy: StrategyName,
) -> None:
    chunker = ChunkerFactory.create(make_config(strategy))

    for text, start, end in chunker.split(SAMPLE_TEXT):
        assert 0 <= start < end <= len(SAMPLE_TEXT)

        assert text == SAMPLE_TEXT[start:end]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_deterministic_output(
    strategy: StrategyName,
) -> None:
    chunker = ChunkerFactory.create(make_config(strategy))

    first = chunker.split(SAMPLE_TEXT)
    second = chunker.split(SAMPLE_TEXT)

    assert first == second


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize(
    "text",
    [
        SAMPLE_TEXT,
        "x" * 1000,
        " " * 200,
        "తెలుగు भाषा AI architecture. " * 30,
    ],
)
def test_complete_text_coverage(
    strategy: StrategyName,
    text: str,
) -> None:
    chunker = ChunkerFactory.create(make_config(strategy))

    covered = [False] * len(text)

    chunks = chunker.split(text)

    previous_start = -1

    for chunk, start, end in chunks:
        assert start > previous_start
        assert chunk == text[start:end]
        assert len(chunk) <= 80

        previous_start = start

        for index in range(start, end):
            covered[index] = True

    assert all(covered)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_high_overlap_progress(
    strategy: StrategyName,
) -> None:
    config = ChunkingConfig(
        strategy=strategy,
        chunk_size=10,
        overlap=9,
        min_chunk_size=1,
    )

    chunker = ChunkerFactory.create(config)

    chunks = chunker.split("x" * 100)

    assert len(chunks) <= 100

    assert chunks[-1][2] == 100


def test_sentence_boundary_preservation() -> None:
    config = ChunkingConfig(
        strategy="sentence",
        chunk_size=30,
        overlap=0,
        min_chunk_size=1,
    )

    text = "First sentence. Second sentence. Third."

    chunks = ChunkerFactory.create(config).split(text)

    assert all(chunk.rstrip().endswith(".") for chunk, _, _ in chunks)


def test_section_boundary_preservation() -> None:
    config = ChunkingConfig(
        strategy="section",
        chunk_size=100,
        overlap=10,
        min_chunk_size=10,
    )

    text = "# Finance\nRevenue increased.\n# Risk\nRisk remained stable."

    chunks = ChunkerFactory.create(config).split(text)

    assert len(chunks) == 2

    assert chunks[0][0].startswith("# Finance")
    assert chunks[1][0].startswith("# Risk")

    assert chunks[0][2] == chunks[1][1]


def test_provenance_preservation() -> None:
    blocks = [
        SourceBlock(
            block_id="block-1",
            text="Revenue increased.",
            page=12,
            section="Finance",
        ),
        SourceBlock(
            block_id="block-2",
            text="Risk decreased.",
            page=13,
            section="Risk",
        ),
    ]

    chunks = chunk_document(blocks)

    assert len(chunks) == 2

    assert chunks[0].block_id == "block-1"
    assert chunks[0].page == 12
    assert chunks[0].section == "Finance"
    assert chunks[0].chunk_index == 0

    assert chunks[1].page == 13
    assert chunks[1].section == "Risk"
    assert chunks[1].chunk_index == 1

    for chunk, block in zip(chunks, blocks, strict=True):
        assert chunk.text == block.text[chunk.start_offset : chunk.end_offset]


def test_internal_section_metadata() -> None:
    blocks = [
        SourceBlock(
            block_id="report-1",
            text="# Finance\nRevenue.\n# Risk\nExposure.",
            page=4,
        )
    ]

    chunks = chunk_document(
        blocks,
        ChunkingConfig(strategy="section"),
    )

    assert [chunk.section for chunk in chunks] == [
        "Finance",
        "Risk",
    ]


def test_chunk_limit_per_block() -> None:
    config = ChunkingConfig(
        strategy="fixed",
        chunk_size=10,
        overlap=0,
        min_chunk_size=1,
        max_chunks_per_document=2,
    )

    chunker = ChunkerFactory.create(config)

    with pytest.raises(ValueError):
        chunker.split("x" * 100)


def test_chunk_limit_across_document() -> None:
    config = ChunkingConfig(max_chunks_per_document=2)

    blocks = [
        SourceBlock(
            block_id=str(index),
            text="Enterprise document content.",
        )
        for index in range(3)
    ]

    with pytest.raises(ValueError):
        chunk_document(blocks, config)
