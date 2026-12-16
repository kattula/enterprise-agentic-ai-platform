from datetime import datetime
from typing import Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: UUID
    tenant_id: str
    filename: str
    status: Literal[
        "received",
        "processing",
        "completed",
        "failed",
    ]
    content_type: str
    content_hash: str
    size_bytes: int
    chunking_strategy: str

    page_count: int | None = None
    chunk_count: int | None = None

    parser_version: str
    chunker_version: str

    attempt_count: int
    error_code: str | None = None

    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(DocumentResponse):
    duplicate: bool
    processing_time_ms: float


class ChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    chunk_id: UUID
    document_id: UUID
    chunk_index: int

    text: str

    page_number: int | None = None
    section: str | None = None

    block_index: int
    start_char: int
    end_char: int

    strategy: str
    chunker_version: str


T = TypeVar("T")


class PaginatedResponse[T](BaseModel):
    items: list[T]

    limit: int
    offset: int

    has_more: bool
    next_offset: int | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
