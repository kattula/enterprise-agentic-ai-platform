import json
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import timedelta
from io import BytesIO
from uuid import uuid4

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .chunking import (
    ChunkingConfig,
    ChunkLimitExceeded,
    SourceBlock,
    chunk_document,
)
from .hashing import calculate_content_hash
from .storage.contracts import (
    ChunkRecord,
    DatabaseBusy,
    DocumentRecord,
    DocumentRepository,
    FileStorage,
    IngestionConflict,
    PermanentIngestionError,
    utc_timestamp,
)
from .storage.local import (
    SUPPORTED_CONTENT_TYPES,
    validate_tenant_id,
)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024

PARSER_VERSION = "parser-v1"
CHUNKER_VERSION = "chunker-v1"

Parser = Callable[
    [bytes, str],
    Iterable[SourceBlock],
]


@dataclass(frozen=True, slots=True)
class IngestionResult:
    document: DocumentRecord
    deduplicated: bool


def serialize_chunking_config(
    config: ChunkingConfig,
) -> str:
    return json.dumps(
        asdict(config),
        sort_keys=True,
        separators=(",", ":"),
    )


def classify_error(error: Exception) -> str:
    if isinstance(error, PermanentIngestionError):
        return error.code

    if isinstance(error, DatabaseBusy):
        return "database_busy"

    if isinstance(error, OSError):
        return "storage_io"

    if isinstance(error, sqlite3.Error):
        return "database_error"

    return "ingestion_error"


def inspect_pdf(
    content: bytes,
    max_pages: int,
) -> int:
    try:
        reader = PdfReader(
            BytesIO(content),
            strict=True,
        )

        if reader.is_encrypted:
            raise PermanentIngestionError("encrypted_pdf")

        page_count = len(reader.pages)

    except (PdfReadError, EOFError) as error:
        raise PermanentIngestionError("corrupt_pdf") from error

    if page_count == 0:
        raise PermanentIngestionError("empty_document")

    if page_count > max_pages:
        raise PermanentIngestionError("pdf_page_limit_exceeded")

    return page_count


class IngestionService:
    def __init__(
        self,
        repository: DocumentRepository,
        storage: FileStorage,
        parser: Parser,
        *,
        parser_version: str = PARSER_VERSION,
        chunker_version: str = CHUNKER_VERSION,
        max_upload_bytes: int = MAX_UPLOAD_BYTES,
        max_pdf_pages: int = 200,
    ) -> None:
        self.repository = repository
        self.storage = storage
        self.parser = parser
        self.parser_version = parser_version
        self.chunker_version = chunker_version

        if max_upload_bytes <= 0 or max_pdf_pages <= 0:
            raise ValueError("Invalid ingestion limits")

        self.max_upload_bytes = max_upload_bytes
        self.max_pdf_pages = max_pdf_pages

    def validate_upload(
        self,
        tenant_id: str,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> None:
        validate_tenant_id(tenant_id)

        if not filename.strip() or len(filename) > 255:
            raise PermanentIngestionError("invalid_filename")

        if content_type not in SUPPORTED_CONTENT_TYPES:
            raise PermanentIngestionError("unsupported_document_type")

        if not content:
            raise PermanentIngestionError("empty_document")

        if len(content) > self.max_upload_bytes:
            raise PermanentIngestionError("upload_size_exceeded")

    def ingest(
        self,
        *,
        tenant_id: str,
        filename: str,
        content_type: str,
        content: bytes,
        config: ChunkingConfig | None = None,
        recover: bool = False,
        stale_after: timedelta = timedelta(minutes=30),
    ) -> IngestionResult:
        self.validate_upload(
            tenant_id,
            filename,
            content_type,
            content,
        )

        config = config or ChunkingConfig()

        config_json = serialize_chunking_config(config)

        content_hash = calculate_content_hash(content)

        document_id = str(uuid4())
        timestamp = utc_timestamp()

        candidate = DocumentRecord(
            document_id=document_id,
            tenant_id=tenant_id,
            filename=filename,
            content_type=content_type,
            content_hash=content_hash,
            size_bytes=len(content),
            source_uri=self.storage.source_uri(
                tenant_id,
                document_id,
                content_type,
            ),
            status="received",
            parser_version=self.parser_version,
            chunker_version=self.chunker_version,
            chunking_config=config_json,
            created_at=timestamp,
            updated_at=timestamp,
        )

        record, created = self.repository.reserve(candidate)

        # Existing document: check processing identity.

        if not created:
            if (
                record.chunking_config != config_json
                or record.parser_version != self.parser_version
                or record.chunker_version != self.chunker_version
                or record.content_type != content_type
            ):
                raise IngestionConflict(
                    "Existing document uses a different processing configuration",
                    code="CHUNK_CONFIGURATION_CONFLICT",
                )

            if record.status == "completed":
                return IngestionResult(
                    document=record,
                    deduplicated=True,
                )

            if not recover:
                code = (
                    "INGESTION_IN_PROGRESS"
                    if record.status in ("received", "processing")
                    else "DOCUMENT_PREVIOUSLY_FAILED"
                )

                raise IngestionConflict(
                    "Existing document cannot be ingested again",
                    code=code,
                )

        # New ingestion or explicitly authorized recovery.

        claimed = self.repository.claim(
            tenant_id,
            record.document_id,
            recovery=not created,
            stale_after=stale_after,
        )

        attempt = claimed.attempt_count

        try:
            # 1. Persist the original uploaded bytes.

            source_uri = self.storage.put(
                tenant_id,
                claimed.document_id,
                content_type,
                content,
            )

            if source_uri != claimed.source_uri:
                raise RuntimeError("Unexpected storage location")

            # 2. Parse and normalize.

            page_count: int | None = None
            if content_type == "application/pdf":
                page_count = inspect_pdf(
                    content,
                    self.max_pdf_pages,
                )

            blocks = list(self.parser(content, content_type))

            if not blocks or not any(block.text.strip() for block in blocks):
                raise PermanentIngestionError("no_extractable_text")

            block_indexes = {
                block.block_id: index for index, block in enumerate(blocks)
            }

            if len(block_indexes) != len(blocks):
                raise ValueError("Duplicate source block identifiers")

            # 3. Reuse the Day 3 chunking engine.

            try:
                spans = chunk_document(
                    blocks,
                    config,
                )
            except ChunkLimitExceeded as error:
                raise PermanentIngestionError("chunk_limit_exceeded") from error

            # 4. Convert spans into persistence records.

            chunks = [
                ChunkRecord(
                    chunk_id=str(uuid4()),
                    document_id=claimed.document_id,
                    tenant_id=tenant_id,
                    chunk_index=span.chunk_index,
                    text=span.text,
                    page_number=span.page,
                    section=span.section,
                    block_index=block_indexes[span.block_id],
                    start_char=span.start_offset,
                    end_char=span.end_offset,
                    strategy=config.strategy,
                    chunker_version=(self.chunker_version),
                    metadata_json=json.dumps({"block_id": span.block_id}),
                )
                for span in spans
            ]

            # 5. Atomically persist chunks and complete.

            completed = self.repository.complete(
                tenant_id, claimed.document_id, attempt, chunks, page_count=page_count
            )

            return IngestionResult(
                document=completed,
                deduplicated=False,
            )

        except IngestionConflict:
            # This attempt may have lost ownership.
            # Do not alter the newer attempt's state.
            raise

        except Exception as error:
            error_code = classify_error(error)

            try:
                self.repository.mark_failed(
                    tenant_id,
                    claimed.document_id,
                    attempt,
                    error_code,
                )

            except Exception as status_error:
                error.add_note(
                    f"Could not persist failure status: {type(status_error).__name__}"
                )

            raise
