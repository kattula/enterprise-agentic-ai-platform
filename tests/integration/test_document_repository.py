import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest

from enterprise_agentic_ai_platform.ingestion.chunking import (
    ChunkingConfig,
    SourceBlock,
)
from enterprise_agentic_ai_platform.ingestion.hashing import (
    calculate_content_hash,
)
from enterprise_agentic_ai_platform.ingestion.service import (
    CHUNKER_VERSION,
    PARSER_VERSION,
    IngestionService,
    serialize_chunking_config,
)
from enterprise_agentic_ai_platform.ingestion.storage import (
    ChunkRecord,
    DatabaseBusy,
    DocumentNotFound,
    DocumentRecord,
    IngestionConflict,
    LocalFileStorage,
    PermanentIngestionError,
    SQLiteDocumentRepository,
)
from enterprise_agentic_ai_platform.ingestion.storage.contracts import (
    utc_timestamp,
)

CONTENT = (
    b"Enterprise AI platform. "
    b"Carbon emissions decreased. "
    b"Revenue increased during the year."
)

CONTENT_TYPE = "text/plain"
TENANT = "tenant-a"


def simple_parser(
    content: bytes,
    content_type: str,
) -> list[SourceBlock]:
    return [
        SourceBlock(
            block_id="block-0",
            text=content.decode("utf-8"),
            page=1,
            section="Introduction",
        )
    ]


@pytest.fixture
def repository(
    tmp_path: Path,
) -> SQLiteDocumentRepository:
    return SQLiteDocumentRepository(tmp_path / "ingestion.db")


@pytest.fixture
def storage(
    tmp_path: Path,
) -> LocalFileStorage:
    return LocalFileStorage(tmp_path)


@pytest.fixture
def service(
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> IngestionService:
    return IngestionService(
        repository,
        storage,
        simple_parser,
    )


def make_candidate(
    storage: LocalFileStorage,
    tenant_id: str = TENANT,
    content: bytes = CONTENT,
) -> DocumentRecord:
    document_id = str(uuid4())
    timestamp = utc_timestamp()

    return DocumentRecord(
        document_id=document_id,
        tenant_id=tenant_id,
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content_hash=calculate_content_hash(content),
        size_bytes=len(content),
        source_uri=storage.source_uri(
            tenant_id,
            document_id,
            CONTENT_TYPE,
        ),
        status="received",
        parser_version=PARSER_VERSION,
        chunker_version=CHUNKER_VERSION,
        chunking_config=serialize_chunking_config(ChunkingConfig()),
        created_at=timestamp,
        updated_at=timestamp,
    )


def make_chunk(
    document: DocumentRecord,
    index: int = 0,
) -> ChunkRecord:
    text = "Enterprise AI"

    return ChunkRecord(
        chunk_id=str(uuid4()),
        document_id=document.document_id,
        tenant_id=document.tenant_id,
        chunk_index=index,
        text=text,
        page_number=1,
        section="Introduction",
        block_index=0,
        start_char=0,
        end_char=len(text),
        strategy="recursive",
        chunker_version=CHUNKER_VERSION,
    )


def mark_stale(
    database_path: Path,
    document: DocumentRecord,
) -> None:
    # Test-only helper: simulate an old processing claim.

    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute(
            """
                UPDATE documents
                SET updated_at = ?
                WHERE tenant_id = ?
                  AND document_id = ?
                """,
            (
                "2000-01-01T00:00:00.000000+00:00",
                document.tenant_id,
                document.document_id,
            ),
        )


# ----------------------------------------------
# Hashing
# ----------------------------------------------


def test_content_hash() -> None:
    first = calculate_content_hash(CONTENT)

    assert first == calculate_content_hash(CONTENT)
    assert first != calculate_content_hash(b"changed")
    assert len(first) == 64


# ----------------------------------------------
# Basic persistence
# ----------------------------------------------


def test_document_and_chunk_persistence(
    service: IngestionService,
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> None:
    result = service.ingest(
        tenant_id=TENANT,
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    document = result.document

    assert document.status == "completed"
    assert document.attempt_count == 1
    assert not result.deduplicated

    assert (
        repository.get(
            TENANT,
            document.document_id,
        )
        == document
    )

    assert (
        storage.read(
            TENANT,
            document.document_id,
            CONTENT_TYPE,
        )
        == CONTENT
    )

    chunks = repository.list_chunks(
        TENANT,
        document.document_id,
    )

    assert len(chunks) == 1
    assert chunks[0].text == CONTENT.decode("utf-8")
    assert chunks[0].page_number == 1
    assert chunks[0].section == "Introduction"
    assert chunks[0].block_index == 0
    assert chunks[0].start_char == 0
    assert chunks[0].end_char == len(chunks[0].text)


# ----------------------------------------------
# Tenant-scoped deduplication
# ----------------------------------------------


def test_same_tenant_deduplication(
    service: IngestionService,
    repository: SQLiteDocumentRepository,
) -> None:
    first = service.ingest(
        tenant_id=TENANT,
        filename="original.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    second = service.ingest(
        tenant_id=TENANT,
        filename="renamed.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    assert not first.deduplicated
    assert second.deduplicated

    assert first.document.document_id == second.document.document_id

    assert second.document.attempt_count == 1

    assert (
        len(
            repository.list_chunks(
                TENANT,
                first.document.document_id,
            )
        )
        == 1
    )


def test_different_tenant_independence(
    service: IngestionService,
) -> None:
    first = service.ingest(
        tenant_id="tenant-a",
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    second = service.ingest(
        tenant_id="tenant-b",
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    assert first.document.content_hash == second.document.content_hash

    assert first.document.document_id != second.document.document_id

    assert first.document.source_uri != second.document.source_uri

    assert not second.deduplicated


def test_cross_tenant_access(
    service: IngestionService,
    repository: SQLiteDocumentRepository,
) -> None:
    result = service.ingest(
        tenant_id="tenant-a",
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    document_id = result.document.document_id

    assert (
        repository.get(
            "tenant-b",
            document_id,
        )
        is None
    )

    assert (
        repository.list_chunks(
            "tenant-b",
            document_id,
        )
        == []
    )

    with pytest.raises(DocumentNotFound):
        repository.claim(
            "tenant-b",
            document_id,
        )


# ----------------------------------------------
# Lifecycle and configuration conflicts
# ----------------------------------------------


def test_received_and_processing_lifecycle(
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> None:
    record, created = repository.reserve(make_candidate(storage))

    assert created
    assert record.status == "received"
    assert record.attempt_count == 0

    claimed = repository.claim(
        TENANT,
        record.document_id,
    )

    assert claimed.status == "processing"
    assert claimed.attempt_count == 1

    with pytest.raises(IngestionConflict):
        repository.claim(
            TENANT,
            record.document_id,
        )


def test_processing_duplicate_conflict(
    service: IngestionService,
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> None:
    record, _ = repository.reserve(make_candidate(storage))

    repository.claim(
        TENANT,
        record.document_id,
    )

    with pytest.raises(IngestionConflict):
        service.ingest(
            tenant_id=TENANT,
            filename="report.txt",
            content_type=CONTENT_TYPE,
            content=CONTENT,
        )


def test_chunk_configuration_conflict(
    service: IngestionService,
) -> None:
    service.ingest(
        tenant_id=TENANT,
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    with pytest.raises(IngestionConflict):
        service.ingest(
            tenant_id=TENANT,
            filename="report.txt",
            content_type=CONTENT_TYPE,
            content=CONTENT,
            config=ChunkingConfig(strategy="fixed"),
        )


# ----------------------------------------------
# Concurrent deduplication
# ----------------------------------------------


def test_concurrent_document_reservation(
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> None:
    barrier = Barrier(2)

    candidates = [
        make_candidate(storage),
        make_candidate(storage),
    ]

    def reserve(
        candidate: DocumentRecord,
    ) -> tuple[DocumentRecord, bool]:
        barrier.wait(timeout=5)

        return repository.reserve(candidate)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(reserve, candidates))

    records = [record for record, _ in results]

    created_count = sum(created for _, created in results)

    assert created_count == 1

    assert records[0].document_id == records[1].document_id


# ----------------------------------------------
# Transaction rollback
# ----------------------------------------------


def test_chunk_transaction_rollback(
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> None:
    record, _ = repository.reserve(make_candidate(storage))

    claimed = repository.claim(
        TENANT,
        record.document_id,
    )

    first = make_chunk(claimed, index=0)
    second = make_chunk(claimed, index=0)

    # Duplicate chunk_index causes the second insert to fail.
    # The first insert must also be rolled back.

    with pytest.raises(sqlite3.IntegrityError):
        repository.complete(
            TENANT,
            claimed.document_id,
            claimed.attempt_count,
            [first, second],
        )

    # Query the raw table, not list_chunks().
    # list_chunks() intentionally hides incomplete documents.

    with closing(sqlite3.connect(repository.database_path)) as connection:
        count = connection.execute(
            """
            SELECT COUNT(*)
            FROM chunks
            WHERE tenant_id = ?
              AND document_id = ?
            """,
            (TENANT, claimed.document_id),
        ).fetchone()[0]

    assert count == 0

    current = repository.get(
        TENANT,
        claimed.document_id,
    )

    assert current is not None
    assert current.status == "processing"

    repository.mark_failed(
        TENANT,
        claimed.document_id,
        claimed.attempt_count,
        "database_error",
    )

    failed = repository.get(
        TENANT,
        claimed.document_id,
    )

    assert failed is not None
    assert failed.status == "failed"


def test_cross_tenant_chunk_rejected(
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> None:
    record, _ = repository.reserve(make_candidate(storage))

    claimed = repository.claim(
        TENANT,
        record.document_id,
    )

    invalid_chunk = replace(
        make_chunk(claimed),
        tenant_id="tenant-b",
    )

    with pytest.raises(ValueError):
        repository.complete(
            TENANT,
            claimed.document_id,
            claimed.attempt_count,
            [invalid_chunk],
        )


# ----------------------------------------------
# File storage and security
# ----------------------------------------------


@pytest.mark.parametrize(
    "tenant_id",
    [
        "../tenant",
        "../../etc",
        "/absolute",
        "tenant/a",
        "",
    ],
)
def test_invalid_tenant_paths(
    storage: LocalFileStorage,
    tenant_id: str,
) -> None:
    with pytest.raises(ValueError):
        storage.source_uri(
            tenant_id,
            str(uuid4()),
            CONTENT_TYPE,
        )


def test_invalid_document_identifier(
    storage: LocalFileStorage,
) -> None:
    with pytest.raises(ValueError):
        storage.source_uri(
            TENANT,
            "../../outside",
            CONTENT_TYPE,
        )


def test_uploaded_filename_not_used_as_path(
    service: IngestionService,
    storage: LocalFileStorage,
) -> None:
    result = service.ingest(
        tenant_id=TENANT,
        filename="../../untrusted.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    destination = storage.root / result.document.source_uri

    assert destination.name == "source.txt"
    assert destination.is_file()

    assert destination.is_relative_to(storage.root / "raw" / TENANT)

    assert destination.read_bytes() == CONTENT


# ----------------------------------------------
# Unsupported and corrupt documents
# ----------------------------------------------


def test_unsupported_document_rejected(
    service: IngestionService,
    repository: SQLiteDocumentRepository,
) -> None:
    with pytest.raises(PermanentIngestionError):
        service.ingest(
            tenant_id=TENANT,
            filename="malware.exe",
            content_type="application/octet-stream",
            content=CONTENT,
        )

    assert (
        repository.get_by_hash(
            TENANT,
            calculate_content_hash(CONTENT),
        )
        is None
    )


def test_permanent_parser_failure(
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> None:
    def corrupt_parser(
        content: bytes,
        content_type: str,
    ) -> list[SourceBlock]:
        raise PermanentIngestionError("corrupt_pdf")

    service = IngestionService(
        repository,
        storage,
        corrupt_parser,
    )

    corrupt_content = b"invalid PDF content"

    with pytest.raises(PermanentIngestionError):
        service.ingest(
            tenant_id=TENANT,
            filename="report.pdf",
            content_type="application/pdf",
            content=corrupt_content,
        )

    record = repository.get_by_hash(
        TENANT,
        calculate_content_hash(corrupt_content),
    )

    assert record is not None
    assert record.status == "failed"
    assert record.error_code == "corrupt_pdf"

    assert (
        repository.list_chunks(
            TENANT,
            record.document_id,
        )
        == []
    )

    with pytest.raises(IngestionConflict):
        service.ingest(
            tenant_id=TENANT,
            filename="report.pdf",
            content_type="application/pdf",
            content=corrupt_content,
            recover=True,
        )


# ----------------------------------------------
# Transient failure recovery
# ----------------------------------------------


def test_transient_storage_failure_recovery(
    service: IngestionService,
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_write(
        *args: object,
        **kwargs: object,
    ) -> str:
        raise OSError("Simulated disk write failure")

    with monkeypatch.context() as patch:
        patch.setattr(
            storage,
            "put",
            failing_write,
        )

        with pytest.raises(OSError):
            service.ingest(
                tenant_id=TENANT,
                filename="report.txt",
                content_type=CONTENT_TYPE,
                content=CONTENT,
            )

    failed = repository.get_by_hash(
        TENANT,
        calculate_content_hash(CONTENT),
    )

    assert failed is not None
    assert failed.status == "failed"
    assert failed.error_code == "storage_io"
    assert failed.attempt_count == 1

    recovered = service.ingest(
        tenant_id=TENANT,
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
        recover=True,
    )

    assert recovered.document.status == "completed"
    assert recovered.document.attempt_count == 2

    assert recovered.document.document_id == failed.document_id


# ----------------------------------------------
# Stale ingestion recovery
# ----------------------------------------------


@pytest.mark.parametrize(
    "initial_status",
    ["received", "processing"],
)
def test_stale_document_recovery(
    service: IngestionService,
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
    initial_status: str,
) -> None:
    record, _ = repository.reserve(make_candidate(storage))

    if initial_status == "processing":
        record = repository.claim(
            TENANT,
            record.document_id,
        )

    mark_stale(
        repository.database_path,
        record,
    )

    recovered = service.ingest(
        tenant_id=TENANT,
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
        recover=True,
    )

    assert recovered.document.status == "completed"

    assert recovered.document.document_id == record.document_id

    assert recovered.document.attempt_count == record.attempt_count + 1


def test_stale_attempt_fencing(
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> None:
    record, _ = repository.reserve(make_candidate(storage))

    first = repository.claim(
        TENANT,
        record.document_id,
    )

    mark_stale(
        repository.database_path,
        first,
    )

    second = repository.claim(
        TENANT,
        record.document_id,
        recovery=True,
    )

    assert second.attempt_count == 2

    with pytest.raises(IngestionConflict):
        repository.complete(
            TENANT,
            record.document_id,
            first.attempt_count,
            [make_chunk(first)],
        )

    with pytest.raises(IngestionConflict):
        repository.mark_failed(
            TENANT,
            record.document_id,
            first.attempt_count,
            "storage_io",
        )

    current = repository.get(
        TENANT,
        record.document_id,
    )

    assert current is not None
    assert current.status == "processing"
    assert current.attempt_count == 2


# ----------------------------------------------
# Database lock handling
# ----------------------------------------------


def test_bounded_database_lock_retry(
    repository: SQLiteDocumentRepository,
    storage: LocalFileStorage,
) -> None:
    candidate = make_candidate(storage)

    with closing(
        sqlite3.connect(
            repository.database_path,
            isolation_level=None,
        )
    ) as connection:
        connection.execute("BEGIN IMMEDIATE")

        try:
            with pytest.raises(DatabaseBusy):
                repository.reserve(candidate)

        finally:
            connection.execute("ROLLBACK")

    record, created = repository.reserve(candidate)

    assert created
    assert record.status == "received"


# ----------------------------------------------
# Persistence across service restarts
# ----------------------------------------------


def test_persistence_after_restart(
    service: IngestionService,
    tmp_path: Path,
) -> None:
    result = service.ingest(
        tenant_id=TENANT,
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    document_id = result.document.document_id

    # Recreate all storage and service components.

    reopened_repository = SQLiteDocumentRepository(tmp_path / "ingestion.db")

    reopened_storage = LocalFileStorage(tmp_path)

    reopened_service = IngestionService(
        reopened_repository,
        reopened_storage,
        simple_parser,
    )

    record = reopened_repository.get(
        TENANT,
        document_id,
    )

    assert record is not None
    assert record.status == "completed"

    assert (
        reopened_storage.read(
            TENANT,
            document_id,
            CONTENT_TYPE,
        )
        == CONTENT
    )

    assert reopened_repository.list_chunks(
        TENANT,
        document_id,
    )

    duplicate = reopened_service.ingest(
        tenant_id=TENANT,
        filename="report.txt",
        content_type=CONTENT_TYPE,
        content=CONTENT,
    )

    assert duplicate.deduplicated

    assert duplicate.document.document_id == document_id
