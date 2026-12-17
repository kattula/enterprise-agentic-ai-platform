import json
import logging
from pathlib import Path
from time import perf_counter
from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    Query,
    Request,
    Response,
    UploadFile,
)

from ...ingestion.chunking import StrategyName
from ...ingestion.metrics import (
    INGESTION_CHUNKS,
    INGESTION_DOCUMENTS,
    INGESTION_DUPLICATES,
    INGESTION_DURATION,
    INGESTION_FAILURES,
    INGESTION_SIZE,
)
from ...ingestion.pipeline import IngestionPipeline
from ...ingestion.storage import DocumentRecord
from ...ingestion.storage.local import validate_tenant_id
from ..errors import (
    ApiError,
    get_request_id,
    map_api_errors,
)
from ..schemas.documents import (
    ChunkResponse,
    DocumentResponse,
    DocumentUploadResponse,
    ErrorResponse,
    PaginatedResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)


FORMAT_MAP: dict[str, tuple[str, str]] = {
    ".pdf": ("application/pdf", "pdf"),
    ".txt": ("text/plain", "txt"),
    ".md": ("text/markdown", "md"),
    ".markdown": ("text/markdown", "md"),
    ".html": ("text/html", "html"),
    ".htm": ("text/html", "html"),
}


GENERIC_CONTENT_TYPES = {
    "",
    "application/octet-stream",
}


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    413: {"model": ErrorResponse},
    415: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    500: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}


# ---------------------------------------------
# Dependencies
# ---------------------------------------------


def get_pipeline(
    request: Request,
) -> IngestionPipeline:
    pipeline = getattr(
        request.app.state,
        "ingestion_pipeline",
        None,
    )

    if pipeline is None:
        raise ApiError(
            503,
            "STORAGE_UNAVAILABLE",
            "Ingestion service is not ready.",
        )

    return cast(IngestionPipeline, pipeline)


def get_tenant(
    request: Request,
    tenant_id: Annotated[
        str,
        Header(alias="X-Tenant-ID"),
    ],
) -> str:
    if request.app.state.settings.environment not in ("development", "testing"):
        raise ApiError(403, "TENANT_AUTH_REQUIRED", "Authenticated tenant required.")
    try:
        validate_tenant_id(tenant_id)

    except ValueError as error:
        raise ApiError(
            400,
            "INVALID_TENANT",
            "Invalid tenant identifier.",
        ) from error

    return tenant_id


PipelineDependency = Annotated[
    IngestionPipeline,
    Depends(get_pipeline),
]

TenantDependency = Annotated[
    str,
    Depends(get_tenant),
]


# ---------------------------------------------
# Upload helpers
# ---------------------------------------------


def resolve_upload_type(
    file: UploadFile,
) -> tuple[str, str]:
    filename = file.filename or ""
    if "/" in filename or "\\" in filename or "\x00" in filename:
        raise ApiError(
            400,
            "INVALID_DOCUMENT",
            "Path-bearing filenames are not allowed.",
        )

    if not filename.strip():
        raise ApiError(
            400,
            "INVALID_DOCUMENT",
            "A filename is required.",
        )

    extension = Path(filename).suffix.lower()

    resolved = FORMAT_MAP.get(extension)

    if resolved is None:
        raise ApiError(
            415,
            "UNSUPPORTED_FILE_TYPE",
            "Supported formats are PDF, TXT, Markdown and HTML.",
        )

    expected_mime, document_format = resolved

    supplied_mime = (file.content_type or "").split(";", 1)[0].strip().lower()

    allowed_mimes = {
        expected_mime,
        *GENERIC_CONTENT_TYPES,
    }

    if document_format == "md":
        allowed_mimes.add("text/plain")
        allowed_mimes.add("text/x-markdown")

    if supplied_mime not in allowed_mimes:
        raise ApiError(
            415,
            "UNSUPPORTED_FILE_TYPE",
            "The file extension and content type are inconsistent.",
        )

    return expected_mime, document_format


def to_document_response(
    document: DocumentRecord,
) -> DocumentResponse:
    metadata = json.loads(document.metadata_json)

    config = json.loads(document.chunking_config)

    return DocumentResponse.model_validate(
        {
            "document_id": document.document_id,
            "tenant_id": document.tenant_id,
            "filename": document.filename,
            "status": document.status,
            "content_type": document.content_type,
            "content_hash": document.content_hash,
            "size_bytes": document.size_bytes,
            "chunking_strategy": config["strategy"],
            "page_count": metadata.get("page_count"),
            "chunk_count": metadata.get("chunk_count"),
            "parser_version": document.parser_version,
            "chunker_version": document.chunker_version,
            "attempt_count": document.attempt_count,
            "error_code": document.error_code,
            "created_at": document.created_at,
            "updated_at": document.updated_at,
        }
    )


# ---------------------------------------------
# POST /api/v1/documents
# ---------------------------------------------


@router.post(
    "",
    status_code=201,
    response_model=DocumentUploadResponse,
    responses={
        200: {
            "model": DocumentUploadResponse,
            "description": "Completed duplicate",
        },
        **ERROR_RESPONSES,
    },
)
def upload_document(
    request: Request,
    response: Response,
    pipeline: PipelineDependency,
    tenant_id: TenantDependency,
    file: Annotated[UploadFile, File()],
    chunking_strategy: Annotated[
        StrategyName | None,
        Form(),
    ] = None,
) -> DocumentUploadResponse:
    started = perf_counter()

    document_format = "unknown"
    outcome = "failed"

    try:
        content_type, document_format = resolve_upload_type(file)

        with map_api_errors(
            request,
            content_type,
        ):
            max_bytes = pipeline.service.max_upload_bytes

            # Read at most one byte above the permitted size.
            content = file.file.read(max_bytes + 1)

            if len(content) > max_bytes:
                raise ApiError(
                    413,
                    "FILE_TOO_LARGE",
                    "The document exceeds the upload limit.",
                )

            if not content:
                raise ApiError(
                    400,
                    "INVALID_DOCUMENT",
                    "The uploaded document is empty.",
                )

            if content_type != "application/pdf" and b"\x00" in content:
                raise ApiError(
                    400,
                    "INVALID_DOCUMENT",
                    "The uploaded text document contains unsupported binary data.",
                )

            result = pipeline.ingest(
                tenant_id=tenant_id,
                filename=file.filename or "",
                content_type=content_type,
                content=content,
                strategy=chunking_strategy,
            )

            document = to_document_response(result.document)

            upload_response = DocumentUploadResponse.model_validate(
                {
                    **document.model_dump(),
                    "page_count": result.page_count,
                    "chunk_count": result.chunk_count,
                    "duplicate": result.duplicate,
                    "processing_time_ms": (result.processing_time_ms),
                }
            )

            if result.duplicate:
                response.status_code = 200

                INGESTION_DUPLICATES.labels(format=document_format).inc()

                outcome = "duplicate"

            else:
                response.status_code = 201

                INGESTION_CHUNKS.labels(format=document_format).observe(
                    result.chunk_count
                )

                INGESTION_SIZE.labels(format=document_format).observe(len(content))

                outcome = "completed"

            response.headers["X-Request-ID"] = get_request_id(request)

            response.headers["Location"] = (
                f"/api/v1/documents/{result.document.document_id}"
            )

            return upload_response

    finally:
        elapsed = perf_counter() - started

        INGESTION_DOCUMENTS.labels(
            format=document_format,
            status=outcome,
        ).inc()

        INGESTION_DURATION.labels(
            format=document_format,
            status=outcome,
        ).observe(elapsed)

        if outcome == "failed":
            INGESTION_FAILURES.labels(format=document_format).inc()

        logger.info(
            "document_upload_finished",
            extra={
                "request_id": get_request_id(request),
                "document_format": document_format,
                "outcome": outcome,
                "duration_ms": round(
                    elapsed * 1000,
                    3,
                ),
            },
        )


# ---------------------------------------------
# GET /api/v1/documents
# ---------------------------------------------


@router.get(
    "",
    response_model=PaginatedResponse[DocumentResponse],
    responses=ERROR_RESPONSES,
)
def list_documents(
    request: Request,
    pipeline: PipelineDependency,
    tenant_id: TenantDependency,
    limit: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 20,
    offset: Annotated[
        int,
        Query(ge=0, le=1_000_000),
    ] = 0,
) -> PaginatedResponse[DocumentResponse]:
    with map_api_errors(request):
        records = pipeline.list_documents(
            tenant_id,
            limit=limit + 1,
            offset=offset,
        )

        has_more = len(records) > limit

        return PaginatedResponse[DocumentResponse](
            items=[to_document_response(record) for record in records[:limit]],
            limit=limit,
            offset=offset,
            has_more=has_more,
            next_offset=(offset + limit if has_more else None),
        )


# ---------------------------------------------
# GET /api/v1/documents/{document_id}
# ---------------------------------------------


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    responses=ERROR_RESPONSES,
)
def get_document(
    request: Request,
    document_id: UUID,
    pipeline: PipelineDependency,
    tenant_id: TenantDependency,
) -> DocumentResponse:
    with map_api_errors(request):
        record = pipeline.get_document(
            tenant_id,
            str(document_id),
        )

        document = to_document_response(record)

        # Older Day 4 documents may not contain
        # processing statistics in metadata_json.
        if document.status == "completed" and document.chunk_count is None:
            document.chunk_count = pipeline.repository.count_chunks(
                tenant_id,
                str(document_id),
            )

        return document


# ---------------------------------------------
# GET /api/v1/documents/{document_id}/chunks
# ---------------------------------------------


@router.get(
    "/{document_id}/chunks",
    response_model=PaginatedResponse[ChunkResponse],
    responses=ERROR_RESPONSES,
)
def list_document_chunks(
    request: Request,
    document_id: UUID,
    pipeline: PipelineDependency,
    tenant_id: TenantDependency,
    limit: Annotated[
        int,
        Query(ge=1, le=200),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0, le=1_000_000),
    ] = 0,
) -> PaginatedResponse[ChunkResponse]:
    with map_api_errors(request):
        records = pipeline.list_chunks(
            tenant_id,
            str(document_id),
            limit=limit + 1,
            offset=offset,
        )

        has_more = len(records) > limit

        return PaginatedResponse[ChunkResponse](
            items=[ChunkResponse.model_validate(record) for record in records[:limit]],
            limit=limit,
            offset=offset,
            has_more=has_more,
            next_offset=(offset + limit if has_more else None),
        )
