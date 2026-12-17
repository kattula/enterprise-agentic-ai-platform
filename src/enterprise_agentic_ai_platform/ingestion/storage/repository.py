import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep
from typing import TypeVar

from .contracts import (
    ChunkRecord,
    DatabaseBusy,
    DocumentNotFound,
    DocumentRecord,
    IngestionConflict,
    utc_timestamp,
)

T = TypeVar("T")

MAX_DB_ATTEMPTS = 4
MAX_INGESTION_ATTEMPTS = 3

RETRYABLE_ERRORS = frozenset({"storage_io", "database_busy"})


class SQLiteDocumentRepository:
    def __init__(
        self,
        database_path: Path,
        *,
        max_retries: int = 2,
    ) -> None:
        if max_retries < 0:
            raise ValueError("Invalid retry limit")

        self.database_path = database_path
        self.max_attempts = 1 + max_retries

        self.database_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.initialize()

    # ------------------------------------------
    # Connection and transaction management
    # ------------------------------------------

    def _retry(
        self,
        operation: Callable[[sqlite3.Connection], T],
    ) -> T:
        for attempt in range(MAX_DB_ATTEMPTS):
            try:
                with closing(
                    sqlite3.connect(
                        self.database_path,
                        timeout=0.2,
                        isolation_level=None,
                    )
                ) as connection:
                    connection.row_factory = sqlite3.Row

                    connection.execute("PRAGMA foreign_keys = ON")

                    try:
                        return operation(connection)

                    except BaseException:
                        if connection.in_transaction:
                            connection.execute("ROLLBACK")
                        raise

            except sqlite3.OperationalError as error:
                code = (getattr(error, "sqlite_errorcode", 0) or 0) & 0xFF

                if code not in (
                    sqlite3.SQLITE_BUSY,
                    sqlite3.SQLITE_LOCKED,
                ):
                    raise

                if attempt == MAX_DB_ATTEMPTS - 1:
                    raise DatabaseBusy("Database lock retry limit exceeded") from error

                sleep(0.05 * (2**attempt))

        raise AssertionError("Unreachable retry state")

    def _transaction(
        self,
        operation: Callable[[sqlite3.Connection], T],
        *,
        write: bool = False,
    ) -> T:
        def execute(connection: sqlite3.Connection) -> T:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")

            result = operation(connection)

            connection.execute("COMMIT")

            return result

        return self._retry(execute)

    def initialize(self) -> None:
        schema_path = Path(__file__).with_name("schema.sql")

        schema = schema_path.read_text(encoding="utf-8")

        def initialize_schema(
            connection: sqlite3.Connection,
        ) -> None:
            connection.executescript("BEGIN IMMEDIATE;\n" + schema + "\nCOMMIT;")

        self._retry(initialize_schema)

    # ------------------------------------------
    # Document lookup
    # ------------------------------------------

    @staticmethod
    def _require(
        connection: sqlite3.Connection,
        tenant_id: str,
        document_id: str,
    ) -> DocumentRecord:
        row = connection.execute(
            """
            SELECT *
            FROM documents
            WHERE tenant_id = ?
              AND document_id = ?
            """,
            (tenant_id, document_id),
        ).fetchone()

        if row is None:
            raise DocumentNotFound(document_id)

        return DocumentRecord(**dict(row))

    def get(
        self,
        tenant_id: str,
        document_id: str,
    ) -> DocumentRecord | None:
        def query(
            connection: sqlite3.Connection,
        ) -> DocumentRecord | None:
            try:
                return self._require(
                    connection,
                    tenant_id,
                    document_id,
                )
            except DocumentNotFound:
                return None

        return self._transaction(query)

    def get_by_hash(
        self,
        tenant_id: str,
        content_hash: str,
    ) -> DocumentRecord | None:
        def query(
            connection: sqlite3.Connection,
        ) -> DocumentRecord | None:
            row = connection.execute(
                """
                SELECT *
                FROM documents
                WHERE tenant_id = ?
                  AND content_hash = ?
                """,
                (tenant_id, content_hash),
            ).fetchone()

            if row is None:
                return None

            return DocumentRecord(**dict(row))

        return self._transaction(query)

    # ------------------------------------------
    # Race-safe document reservation
    # ------------------------------------------

    def reserve(
        self,
        candidate: DocumentRecord,
    ) -> tuple[DocumentRecord, bool]:
        if candidate.status != "received" or candidate.attempt_count != 0:
            raise ValueError("New documents must be received")

        def insert(
            connection: sqlite3.Connection,
        ) -> tuple[DocumentRecord, bool]:
            cursor = connection.execute(
                """
                INSERT INTO documents (
                    document_id,
                    tenant_id,
                    filename,
                    content_type,
                    content_hash,
                    size_bytes,
                    source_uri,
                    status,
                    parser_version,
                    chunker_version,
                    chunking_config,
                    metadata_json,
                    error_code,
                    attempt_count,
                    created_at,
                    updated_at
                )
                VALUES (
                    :document_id,
                    :tenant_id,
                    :filename,
                    :content_type,
                    :content_hash,
                    :size_bytes,
                    :source_uri,
                    :status,
                    :parser_version,
                    :chunker_version,
                    :chunking_config,
                    :metadata_json,
                    :error_code,
                    :attempt_count,
                    :created_at,
                    :updated_at
                )
                ON CONFLICT (
                    tenant_id, content_hash
                ) DO NOTHING
                """,
                asdict(candidate),
            )

            created = cursor.rowcount == 1

            row = connection.execute(
                """
                SELECT *
                FROM documents
                WHERE tenant_id = ?
                  AND content_hash = ?
                """,
                (
                    candidate.tenant_id,
                    candidate.content_hash,
                ),
            ).fetchone()

            if row is None:
                raise RuntimeError("Document reservation failed")

            return DocumentRecord(**dict(row)), created

        return self._transaction(insert, write=True)

    # ------------------------------------------
    # Claim ingestion ownership
    # ------------------------------------------

    def claim(
        self,
        tenant_id: str,
        document_id: str,
        *,
        recovery: bool = False,
        stale_after: timedelta = timedelta(minutes=30),
    ) -> DocumentRecord:
        if stale_after <= timedelta(0):
            raise ValueError("Invalid stale threshold")

        def update(
            connection: sqlite3.Connection,
        ) -> DocumentRecord:
            record = self._require(
                connection,
                tenant_id,
                document_id,
            )

            if record.attempt_count >= self.max_attempts:
                raise IngestionConflict("Ingestion attempt limit exceeded")

            if not recovery:
                eligible = record.status == "received" and record.attempt_count == 0

            elif record.status == "failed":
                eligible = record.error_code in RETRYABLE_ERRORS

            elif record.status in (
                "received",
                "processing",
            ):
                cutoff = datetime.now(UTC) - stale_after

                eligible = datetime.fromisoformat(record.updated_at) <= cutoff

            else:
                eligible = False

            if not eligible:
                raise IngestionConflict("Document is not eligible for ingestion")

            cursor = connection.execute(
                """
                UPDATE documents
                SET status = 'processing',
                    attempt_count = attempt_count + 1,
                    error_code = NULL,
                    updated_at = ?
                WHERE tenant_id = ?
                  AND document_id = ?
                  AND status = ?
                  AND attempt_count = ?
                """,
                (
                    utc_timestamp(),
                    tenant_id,
                    document_id,
                    record.status,
                    record.attempt_count,
                ),
            )

            if cursor.rowcount != 1:
                raise IngestionConflict("Document claim was lost")

            return self._require(
                connection,
                tenant_id,
                document_id,
            )

        return self._transaction(update, write=True)

    # ------------------------------------------
    # Atomic chunk persistence and completion
    # ------------------------------------------

    def complete(
        self,
        tenant_id: str,
        document_id: str,
        attempt: int,
        chunks: list[ChunkRecord],
        *,
        page_count: int | None = None,
    ) -> DocumentRecord:
        if not chunks:
            raise ValueError("Cannot persist empty chunks")

        def persist(
            connection: sqlite3.Connection,
        ) -> DocumentRecord:
            record = self._require(
                connection,
                tenant_id,
                document_id,
            )

            if record.status != "processing" or record.attempt_count != attempt:
                raise IngestionConflict("Ingestion attempt is no longer active")

            for chunk in chunks:
                if chunk.tenant_id != tenant_id or chunk.document_id != document_id:
                    raise ValueError("Chunk ownership mismatch")

                if chunk.chunker_version != record.chunker_version:
                    raise ValueError("Chunker version mismatch")

                if chunk.end_char - chunk.start_char != len(chunk.text):
                    raise ValueError("Invalid chunk character offsets")

            connection.executemany(
                """
                INSERT INTO chunks (
                    chunk_id,
                    document_id,
                    tenant_id,
                    chunk_index,
                    text,
                    page_number,
                    section,
                    block_index,
                    start_char,
                    end_char,
                    strategy,
                    chunker_version,
                    metadata_json
                )
                VALUES (
                    :chunk_id,
                    :document_id,
                    :tenant_id,
                    :chunk_index,
                    :text,
                    :page_number,
                    :section,
                    :block_index,
                    :start_char,
                    :end_char,
                    :strategy,
                    :chunker_version,
                    :metadata_json
                )
                """,
                [asdict(chunk) for chunk in chunks],
            )

            metadata = json.loads(record.metadata_json)
            metadata["chunk_count"] = len(chunks)
            metadata["page_count"] = page_count

            cursor = connection.execute(
                """
                UPDATE documents
                SET status = 'completed',
                    error_code = NULL,
                    metadata_json = ?,
                    updated_at = ?
                WHERE tenant_id = ?
                  AND document_id = ?
                  AND status = 'processing'
                  AND attempt_count = ?
                """,
                (
                    json.dumps(metadata),
                    utc_timestamp(),
                    tenant_id,
                    document_id,
                    attempt,
                ),
            )

            if cursor.rowcount != 1:
                raise IngestionConflict("Document completion was lost")

            return self._require(
                connection,
                tenant_id,
                document_id,
            )

        return self._transaction(persist, write=True)

    # ------------------------------------------
    # Failure management
    # ------------------------------------------

    def mark_failed(
        self,
        tenant_id: str,
        document_id: str,
        attempt: int,
        error_code: str,
    ) -> None:
        def update(
            connection: sqlite3.Connection,
        ) -> None:
            cursor = connection.execute(
                """
                UPDATE documents
                SET status = 'failed',
                    error_code = ?,
                    updated_at = ?
                WHERE tenant_id = ?
                  AND document_id = ?
                  AND status = 'processing'
                  AND attempt_count = ?
                """,
                (
                    error_code,
                    utc_timestamp(),
                    tenant_id,
                    document_id,
                    attempt,
                ),
            )

            if cursor.rowcount != 1:
                raise IngestionConflict("Cannot fail an inactive attempt")

        self._transaction(update, write=True)

    # ------------------------------------------
    # Tenant-scoped chunk retrieval
    # ------------------------------------------

    def list_chunks(
        self,
        tenant_id: str,
        document_id: str,
    ) -> list[ChunkRecord]:
        def query(
            connection: sqlite3.Connection,
        ) -> list[ChunkRecord]:
            rows = connection.execute(
                """
                SELECT chunks.*
                FROM chunks
                JOIN documents
                  ON chunks.tenant_id = documents.tenant_id
                 AND chunks.document_id = documents.document_id
                WHERE chunks.tenant_id = ?
                  AND chunks.document_id = ?
                  AND documents.status = 'completed'
                ORDER BY chunks.chunk_index
                """,
                (tenant_id, document_id),
            ).fetchall()

            return [ChunkRecord(**dict(row)) for row in rows]

        return self._transaction(query)

    @staticmethod
    def _validate_pagination(
        limit: int,
        offset: int,
    ) -> None:
        if not 1 <= limit <= 201:
            raise ValueError("Invalid pagination limit")

        if offset < 0:
            raise ValueError("Invalid pagination offset")

    def list_documents(
        self,
        tenant_id: str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> list[DocumentRecord]:
        self._validate_pagination(limit, offset)

        def query(
            connection: sqlite3.Connection,
        ) -> list[DocumentRecord]:
            rows = connection.execute(
                """
                SELECT *
                FROM documents
                WHERE tenant_id = ?
                ORDER BY created_at DESC, document_id DESC
                LIMIT ? OFFSET ?
                """,
                (tenant_id, limit, offset),
            ).fetchall()

            return [DocumentRecord(**dict(row)) for row in rows]

        return self._transaction(query)

    def list_chunks_page(
        self,
        tenant_id: str,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ChunkRecord]:
        self._validate_pagination(limit, offset)

        def query(
            connection: sqlite3.Connection,
        ) -> list[ChunkRecord]:
            document = self._require(
                connection,
                tenant_id,
                document_id,
            )

            if document.status != "completed":
                raise IngestionConflict("Document chunks are not available")

            rows = connection.execute(
                """
                SELECT *
                FROM chunks
                WHERE tenant_id = ?
                  AND document_id = ?
                ORDER BY chunk_index
                LIMIT ? OFFSET ?
                """,
                (
                    tenant_id,
                    document_id,
                    limit,
                    offset,
                ),
            ).fetchall()

            return [ChunkRecord(**dict(row)) for row in rows]

        return self._transaction(query)

    def count_chunks(
        self,
        tenant_id: str,
        document_id: str,
    ) -> int:
        def query(
            connection: sqlite3.Connection,
        ) -> int:
            self._require(
                connection,
                tenant_id,
                document_id,
            )

            row = connection.execute(
                """
                SELECT COUNT(*)
                FROM chunks
                WHERE tenant_id = ?
                  AND document_id = ?
                """,
                (tenant_id, document_id),
            ).fetchone()

            return int(row[0])

        return self._transaction(query)

    def check_ready(self) -> None:
        def probe(
            connection: sqlite3.Connection,
        ) -> None:
            connection.execute("SELECT document_id FROM documents LIMIT 0")

            connection.execute("SELECT chunk_id FROM chunks LIMIT 0")

        self._transaction(probe, write=True)

    def completed_chunks(
        self, tenant_id: str, after: str, limit: int
    ) -> list[ChunkRecord]:
        """Page by immutable chunk ID without holding a lock during inference."""

        def query(connection: sqlite3.Connection) -> list[ChunkRecord]:
            rows = connection.execute(
                """
                SELECT c.* FROM chunks c JOIN documents d
                USING (tenant_id,document_id)
                WHERE c.tenant_id=? AND d.status='completed' AND c.chunk_id>?
                ORDER BY c.chunk_id LIMIT ?
            """,
                (tenant_id, after, limit),
            )
            return [ChunkRecord(**dict(row)) for row in rows]

        return self._transaction(query)

    def cache_tokens(
        self, tenant_id: str, version: int, rows: list[tuple[str, str, str]]
    ) -> None:
        def write(connection: sqlite3.Connection) -> None:
            connection.executemany(
                """
                INSERT OR REPLACE INTO bm25_tokens
                SELECT chunk_id, ?, ?, ? FROM chunks WHERE tenant_id=? AND chunk_id=?
                """,
                [
                    (version, digest, tokens, tenant_id, key)
                    for key, digest, tokens in rows
                ],
            )

        self._transaction(write, write=True)

    def cached_tokens(
        self, tenant_id: str, version: int, keys: list[str]
    ) -> dict[str, tuple[str, str]]:
        def read(connection: sqlite3.Connection) -> dict[str, tuple[str, str]]:
            placeholders = ",".join("?" for _ in keys)
            rows = connection.execute(
                f"""
                SELECT chunk_id,text_hash,tokens_json FROM bm25_tokens
                JOIN chunks USING (chunk_id)
                WHERE tenant_id=? AND version=? AND chunk_id IN ({placeholders})
                """,
                (tenant_id, version, *keys),
            )
            return {key: (digest, tokens) for key, digest, tokens in rows}

        return self._transaction(read)
