import logging
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import (
    HTTPException as StarletteHTTPException,
)
from starlette.responses import Response

from ..ingestion.storage import (
    DatabaseBusy,
    DocumentNotFound,
    IngestionConflict,
    PermanentIngestionError,
)

logger = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def get_request_id(request: Request) -> str:
    request_id = getattr(
        request.state,
        "request_id",
        None,
    )

    if not isinstance(request_id, str) or not request_id:
        request_id = f"req-{uuid4().hex}"
        request.state.request_id = request_id

    return request_id


def error_response(
    request: Request,
    error: ApiError,
) -> JSONResponse:
    request_id = get_request_id(request)

    return JSONResponse(
        status_code=error.status_code,
        content={
            "error": {
                "code": error.code,
                "message": error.message,
                "request_id": request_id,
            }
        },
        headers={
            "X-Request-ID": request_id,
            **({"WWW-Authenticate": "Bearer"} if error.status_code == 401 else {}),
        },
    )


def map_ingestion_error(
    error: Exception,
    content_type: str | None = None,
) -> ApiError:
    if (
        isinstance(error, PermanentIngestionError)
        and error.code == "chunk_limit_exceeded"
    ):
        return ApiError(
            422,
            "CHUNK_LIMIT_EXCEEDED",
            "The document exceeds the permitted number of chunks.",
        )

    if isinstance(error, ApiError):
        return error

    if isinstance(error, DocumentNotFound):
        return ApiError(
            404,
            "DOCUMENT_NOT_FOUND",
            "Document not found.",
        )

    if isinstance(error, IngestionConflict):
        return ApiError(
            409,
            error.code,
            "The document conflicts with its current ingestion state or configuration.",
        )

    if isinstance(error, PermanentIngestionError):
        if error.code == "unsupported_document_type":
            return ApiError(
                415,
                "UNSUPPORTED_FILE_TYPE",
                "Supported formats are PDF, TXT, Markdown and HTML.",
            )

        if error.code == "upload_size_exceeded":
            return ApiError(
                413,
                "FILE_TOO_LARGE",
                "The document exceeds the upload limit.",
            )

        if error.code == "no_extractable_text":
            if content_type == "application/pdf":
                return ApiError(
                    422,
                    "OCR_REQUIRED",
                    "The PDF has no extractable text.",
                )

            return ApiError(
                422,
                "NO_EXTRACTABLE_TEXT",
                "The document has no extractable text.",
            )

        if error.code in {
            "corrupt_pdf",
            "encrypted_pdf",
        }:
            return ApiError(
                422,
                "INVALID_PDF",
                "The PDF is corrupt, encrypted or cannot be processed.",
            )

        if error.code == "pdf_page_limit_exceeded":
            return ApiError(
                422,
                "PDF_PAGE_LIMIT_EXCEEDED",
                "The PDF exceeds the configured page limit.",
            )

        return ApiError(
            400,
            "INVALID_DOCUMENT",
            "The document is invalid.",
        )

    if isinstance(error, (DatabaseBusy, OSError)):
        return ApiError(
            503,
            "STORAGE_UNAVAILABLE",
            "Document storage is temporarily unavailable.",
        )

    if isinstance(error, UnicodeError):
        return ApiError(
            422,
            "INVALID_TEXT_ENCODING",
            "The document text encoding is unsupported.",
        )

    return ApiError(
        500,
        "INGESTION_FAILED",
        "An unexpected ingestion error occurred.",
    )


@contextmanager
def map_api_errors(
    request: Request,
    content_type: str | None = None,
) -> Iterator[None]:
    try:
        yield

    except Exception as error:
        mapped = map_ingestion_error(
            error,
            content_type,
        )

        if mapped.status_code >= 500:
            logger.error(
                "document_operation_failed",
                extra={
                    "request_id": get_request_id(request),
                    "error_code": mapped.code,
                    "exception_type": type(error).__name__,
                },
            )

        if mapped is error:
            raise
        raise mapped from error


def is_platform_request(request: Request) -> bool:
    path = request.url.path

    return path in {
        "/api/v1/documents",
        "/api/v1/query",
        "/api/v1/inference/generate",
    } or path.startswith("/api/v1/documents/")


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(
        request: Request,
        error: ApiError,
    ) -> JSONResponse:
        return error_response(request, error)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        error: RequestValidationError,
    ) -> Response:
        if not is_platform_request(request):
            return await request_validation_exception_handler(
                request,
                error,
            )

        return error_response(
            request,
            ApiError(
                422,
                "VALIDATION_ERROR",
                "Invalid request parameters.",
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request,
        error: StarletteHTTPException,
    ) -> Response:
        if not is_platform_request(request):
            return await http_exception_handler(
                request,
                error,
            )

        return error_response(
            request,
            ApiError(
                error.status_code,
                "HTTP_REQUEST_ERROR",
                "The request could not be processed.",
            ),
        )
