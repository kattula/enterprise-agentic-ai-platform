from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class DocumentStatus(StrEnum):
    RECEIVED = "received"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ChunkingStrategy(StrEnum):
    FIXED = "fixed"
    RECURSIVE = "recursive"
    SENTENCE = "sentence"
    SECTION = "section"


class TextBlock(BaseModel):
    text: str
    page_number: int | None = None
    section: str | None = None


class Document(BaseModel):
    document_id: UUID = Field(default_factory=uuid4)
    tenant_id: str
    filename: str
    content_type: str
    content_hash: str
    size_bytes: int
    source_uri: str

    status: DocumentStatus = DocumentStatus.RECEIVED

    parser_version: str = "1"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    metadata: dict[str, str] = Field(default_factory=dict)


class Chunk(BaseModel):
    chunk_id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    tenant_id: str

    text: str
    chunk_index: int

    page_number: int | None = None
    section: str | None = None
    block_index: int
    start_char: int
    end_char: int

    strategy: ChunkingStrategy
    chunker_version: str = "1"

    metadata: dict[str, str] = Field(default_factory=dict)
