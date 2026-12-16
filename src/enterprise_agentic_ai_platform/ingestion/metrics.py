from prometheus_client import Counter, Histogram

INGESTION_DOCUMENTS = Counter(
    "ingestion_documents_total",
    "Document ingestion requests reaching the upload handler",
    ["format", "status"],
)

INGESTION_FAILURES = Counter(
    "ingestion_failures_total",
    "Unsuccessful document upload requests",
    ["format"],
)

INGESTION_DUPLICATES = Counter(
    "ingestion_duplicates_total",
    "Completed duplicate documents returned",
    ["format"],
)

INGESTION_DURATION = Histogram(
    "ingestion_duration_seconds",
    "Document upload handler duration in seconds",
    ["format", "status"],
    buckets=(
        0.01,
        0.05,
        0.1,
        0.25,
        0.5,
        1.0,
        2.5,
        5.0,
        10.0,
        30.0,
        60.0,
    ),
)

INGESTION_CHUNKS = Histogram(
    "ingestion_chunks_per_document",
    "Chunks generated per newly completed document",
    ["format"],
    buckets=(
        1,
        5,
        10,
        25,
        50,
        100,
        250,
        500,
        1000,
        2500,
        5000,
    ),
)

INGESTION_SIZE = Histogram(
    "ingestion_document_size_bytes",
    "Document size for new successful ingestions",
    ["format"],
    buckets=(
        1024,
        10 * 1024,
        100 * 1024,
        500 * 1024,
        1024 * 1024,
        5 * 1024 * 1024,
        10 * 1024 * 1024,
    ),
)
