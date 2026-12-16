from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol


def utc_timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


class IngestionConflict(RuntimeError):
    """An ingestion operation conflicts with current state."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "INGESTION_CONFLICT",
    ) -> None:
        self.code = code
        super().__init__(message)


class DocumentNotFound(LookupError):
    """Document does not exist in the specified tenant."""


class DatabaseBusy(RuntimeError):
    """Database remains locked after bounded retries."""


class PermanentIngestionError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class DocumentRecord:
    document_id: str
    tenant_id: str
    filename: str
    content_type: str
    content_hash: str
    size_bytes: int
    source_uri: str
    status: str
    parser_version: str
    chunker_version: str
    chunking_config: str
    created_at: str
    updated_at: str
    metadata_json: str = "{}"
    error_code: str | None = None
    attempt_count: int = 0


@dataclass(frozen=True, slots=True)
class ChunkRecord:
    chunk_id: str
    document_id: str
    tenant_id: str
    chunk_index: int
    text: str
    page_number: int | None
    section: str | None
    block_index: int
    start_char: int
    end_char: int
    strategy: str
    chunker_version: str
    metadata_json: str = "{}"


class FileStorage(Protocol):
    def source_uri(
        self,
        tenant_id: str,
        document_id: str,
        content_type: str,
    ) -> str: ...

    def put(
        self,
        tenant_id: str,
        document_id: str,
        content_type: str,
        content: bytes,
    ) -> str: ...

    def check_ready(self) -> None: ...


class DocumentRepository(Protocol):
    def reserve(
        self,
        candidate: DocumentRecord,
    ) -> tuple[DocumentRecord, bool]: ...

    def get(
        self,
        tenant_id: str,
        document_id: str,
    ) -> DocumentRecord | None: ...

    def claim(
        self,
        tenant_id: str,
        document_id: str,
        *,
        recovery: bool = False,
        stale_after: timedelta = timedelta(minutes=30),
    ) -> DocumentRecord: ...

    def complete(
        self,
        tenant_id: str,
        document_id: str,
        attempt: int,
        chunks: list[ChunkRecord],
        *,
        page_count: int | None = None,
    ) -> DocumentRecord: ...

    def mark_failed(
        self,
        tenant_id: str,
        document_id: str,
        attempt: int,
        error_code: str,
    ) -> None: ...

    def list_chunks(
        self,
        tenant_id: str,
        document_id: str,
    ) -> list[ChunkRecord]: ...

    def list_documents(
        self,
        tenant_id: str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> list[DocumentRecord]: ...

    def list_chunks_page(
        self,
        tenant_id: str,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ChunkRecord]: ...

    def count_chunks(
        self,
        tenant_id: str,
        document_id: str,
    ) -> int: ...

    def check_ready(self) -> None: ...
