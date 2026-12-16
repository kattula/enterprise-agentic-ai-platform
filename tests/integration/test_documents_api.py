from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from enterprise_agentic_ai_platform.api.app import (
    create_app,
)
from enterprise_agentic_ai_platform.core.config import (
    Settings,
)
from enterprise_agentic_ai_platform.ingestion.storage import (
    DatabaseBusy,
)

HEADERS = {
    "X-Tenant-ID": "tenant-demo",
}

TEXT_CONTENT = (
    b"Enterprise AI platform. "
    b"Renewable energy adoption increased. "
    b"Revenue increased during the year."
)

MARKDOWN_CONTENT = (
    b"# Environment\n\n"
    b"Renewable energy adoption increased.\n\n"
    b"# Governance\n\n"
    b"The audit committee reviewed enterprise risks."
)

HTML_CONTENT = (
    b"<html><body>"
    b"<h1>Environmental Performance</h1>"
    b"<p>Carbon emissions decreased.</p>"
    b"</body></html>"
)


# ---------------------------------------------
# Self-contained synthetic PDF fixture
# ---------------------------------------------


def make_pdf() -> bytes:
    stream = b"BT /F1 12 Tf 72 720 Td (Enterprise AI ingestion test document.) Tj ET"

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R "
            b"/MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> "
            b"/Contents 5 0 R >>"
        ),
        (b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"),
        (f"<< /Length {len(stream)} >>\nstream\n").encode() + stream + b"\nendstream",
    ]

    pdf = bytearray(b"%PDF-1.4\n")

    offsets = [0]

    for index, obj in enumerate(
        objects,
        start=1,
    ):
        offsets.append(len(pdf))

        pdf.extend(f"{index} 0 obj\n".encode())

        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)

    pdf.extend(f"xref\n0 {len(offsets)}\n".encode())

    pdf.extend(b"0000000000 65535 f \n")

    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())

    pdf.extend(
        (
            "trailer\n"
            f"<< /Size {len(offsets)} /Root 1 0 R >>\n"
            "startxref\n"
            f"{xref_offset}\n"
            "%%EOF\n"
        ).encode()
    )

    return bytes(pdf)


# ---------------------------------------------
# Application fixture
# ---------------------------------------------


@pytest.fixture
def client(
    tmp_path: Path,
) -> Iterator[TestClient]:
    settings = Settings(
        ingestion_data_dir=tmp_path,
        ingestion_chunk_size=100,
        ingestion_chunk_overlap=10,
        ingestion_min_chunk_size=10,
    )

    app = create_app(settings)

    with TestClient(app) as test_client:
        yield test_client


def upload(
    client: TestClient,
    *,
    filename: str = "report.txt",
    content: bytes = TEXT_CONTENT,
    content_type: str = "text/plain",
    tenant: str = "tenant-demo",
    strategy: str = "recursive",
) -> Any:
    return client.post(
        "/api/v1/documents",
        headers={
            "X-Tenant-ID": tenant,
        },
        files={
            "file": (
                filename,
                content,
                content_type,
            )
        },
        data={
            "chunking_strategy": strategy,
        },
    )


def assert_error(
    response: Any,
    status_code: int,
    error_code: str,
) -> None:
    assert response.status_code == status_code

    body = response.json()

    assert body["error"]["code"] == error_code
    assert body["error"]["message"]
    assert body["error"]["request_id"]


# ---------------------------------------------
# Upload all supported document types
# ---------------------------------------------


@pytest.mark.parametrize(
    "filename,content_type,content",
    [
        (
            "report.txt",
            "text/plain",
            TEXT_CONTENT,
        ),
        (
            "report.md",
            "text/markdown",
            MARKDOWN_CONTENT,
        ),
        (
            "report.html",
            "text/html",
            HTML_CONTENT,
        ),
        (
            "report.pdf",
            "application/pdf",
            make_pdf(),
        ),
    ],
)
def test_upload_supported_documents(
    client: TestClient,
    filename: str,
    content_type: str,
    content: bytes,
) -> None:
    response = upload(
        client,
        filename=filename,
        content_type=content_type,
        content=content,
    )

    assert response.status_code == 201

    body = response.json()

    assert body["document_id"]
    assert body["tenant_id"] == "tenant-demo"
    assert body["filename"] == filename
    assert body["status"] == "completed"
    assert body["content_type"] == content_type
    assert body["chunk_count"] > 0
    assert body["duplicate"] is False
    assert body["processing_time_ms"] >= 0

    if content_type == "application/pdf":
        assert body["page_count"] == 1
    else:
        assert body["page_count"] is None

    assert response.headers["location"] == (f"/api/v1/documents/{body['document_id']}")


# ---------------------------------------------
# Deduplication
# ---------------------------------------------


def test_completed_duplicate(
    client: TestClient,
) -> None:
    first = upload(client)
    second = upload(client)

    assert first.status_code == 201
    assert second.status_code == 200

    assert first.json()["document_id"] == second.json()["document_id"]

    assert second.json()["duplicate"] is True


def test_configuration_conflict(
    client: TestClient,
) -> None:
    first = upload(
        client,
        strategy="recursive",
    )

    assert first.status_code == 201

    second = upload(
        client,
        strategy="fixed",
    )

    assert_error(
        second,
        409,
        "CHUNK_CONFIGURATION_CONFLICT",
    )


# ---------------------------------------------
# Tenant isolation
# ---------------------------------------------


def test_different_tenant_same_content(
    client: TestClient,
) -> None:
    first = upload(
        client,
        tenant="tenant-a",
    )

    second = upload(
        client,
        tenant="tenant-b",
    )

    assert first.status_code == 201
    assert second.status_code == 201

    assert first.json()["document_id"] != second.json()["document_id"]


def test_cross_tenant_metadata_access(
    client: TestClient,
) -> None:
    first = upload(client)

    document_id = first.json()["document_id"]

    response = client.get(
        f"/api/v1/documents/{document_id}",
        headers={
            "X-Tenant-ID": "tenant-other",
        },
    )

    assert_error(
        response,
        404,
        "DOCUMENT_NOT_FOUND",
    )


def test_cross_tenant_chunk_access(
    client: TestClient,
) -> None:
    first = upload(client)

    document_id = first.json()["document_id"]

    response = client.get(
        f"/api/v1/documents/{document_id}/chunks",
        headers={
            "X-Tenant-ID": "tenant-other",
        },
    )

    assert_error(
        response,
        404,
        "DOCUMENT_NOT_FOUND",
    )


def test_document_listing_is_tenant_scoped(
    client: TestClient,
) -> None:
    upload(
        client,
        tenant="tenant-a",
    )

    upload(
        client,
        tenant="tenant-b",
    )

    response = client.get(
        "/api/v1/documents",
        headers={
            "X-Tenant-ID": "tenant-a",
        },
    )

    assert response.status_code == 200

    items = response.json()["items"]

    assert len(items) == 1
    assert items[0]["tenant_id"] == "tenant-a"


# ---------------------------------------------
# Metadata and chunk retrieval
# ---------------------------------------------


def test_get_document_metadata(
    client: TestClient,
) -> None:
    created = upload(client)

    document_id = created.json()["document_id"]

    response = client.get(
        f"/api/v1/documents/{document_id}",
        headers=HEADERS,
    )

    assert response.status_code == 200

    body = response.json()

    assert body["document_id"] == document_id
    assert body["status"] == "completed"
    assert body["chunk_count"] > 0
    assert "source_uri" not in body


def test_retrieve_chunks(
    client: TestClient,
) -> None:
    created = upload(client)

    document_id = created.json()["document_id"]

    response = client.get(
        f"/api/v1/documents/{document_id}/chunks",
        headers=HEADERS,
    )

    assert response.status_code == 200

    chunks = response.json()["items"]

    assert chunks

    assert chunks[0]["chunk_index"] == 0
    assert chunks[0]["text"]

    for chunk in chunks:
        assert chunk["end_char"] - chunk["start_char"] == len(chunk["text"])


def test_document_not_found(
    client: TestClient,
) -> None:
    response = client.get(
        f"/api/v1/documents/{uuid4()}",
        headers=HEADERS,
    )

    assert_error(
        response,
        404,
        "DOCUMENT_NOT_FOUND",
    )


# ---------------------------------------------
# Pagination
# ---------------------------------------------


def test_document_pagination(
    client: TestClient,
) -> None:
    for index in range(5):
        response = upload(
            client,
            content=f"Document {index}".encode(),
        )

        assert response.status_code == 201

    first = client.get(
        "/api/v1/documents?limit=2&offset=0",
        headers=HEADERS,
    ).json()

    assert len(first["items"]) == 2
    assert first["has_more"] is True
    assert first["next_offset"] == 2

    second = client.get(
        "/api/v1/documents?limit=2&offset=2",
        headers=HEADERS,
    ).json()

    first_ids = {item["document_id"] for item in first["items"]}

    second_ids = {item["document_id"] for item in second["items"]}

    assert first_ids.isdisjoint(second_ids)

    third = client.get(
        "/api/v1/documents?limit=2&offset=4",
        headers=HEADERS,
    ).json()

    assert len(third["items"]) == 1
    assert third["has_more"] is False


def test_chunk_pagination(
    client: TestClient,
) -> None:
    created = upload(
        client,
        content=(b"Enterprise document ingestion. " * 100),
        strategy="fixed",
    )

    assert created.status_code == 201

    document_id = created.json()["document_id"]

    first = client.get(
        f"/api/v1/documents/{document_id}/chunks?limit=3&offset=0",
        headers=HEADERS,
    ).json()

    second = client.get(
        f"/api/v1/documents/{document_id}/chunks?limit=3&offset=3",
        headers=HEADERS,
    ).json()

    assert first["has_more"] is True
    assert first["next_offset"] == 3

    assert [chunk["chunk_index"] for chunk in first["items"]] == [0, 1, 2]

    assert [chunk["chunk_index"] for chunk in second["items"]] == [3, 4, 5]


# ---------------------------------------------
# Request validation
# ---------------------------------------------


def test_empty_upload(
    client: TestClient,
) -> None:
    response = upload(
        client,
        content=b"",
    )

    assert_error(
        response,
        400,
        "INVALID_DOCUMENT",
    )


def test_unsupported_file(
    client: TestClient,
) -> None:
    response = upload(
        client,
        filename="report.exe",
        content_type="application/octet-stream",
    )

    assert_error(
        response,
        415,
        "UNSUPPORTED_FILE_TYPE",
    )


def test_mime_type_mismatch(
    client: TestClient,
) -> None:
    response = upload(
        client,
        filename="report.pdf",
        content_type="text/plain",
    )

    assert_error(
        response,
        415,
        "UNSUPPORTED_FILE_TYPE",
    )


def test_invalid_tenant(
    client: TestClient,
) -> None:
    response = upload(
        client,
        tenant="../outside",
    )

    assert_error(
        response,
        400,
        "INVALID_TENANT",
    )


def test_missing_tenant_header(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/documents")

    assert_error(
        response,
        422,
        "VALIDATION_ERROR",
    )


def test_invalid_chunking_strategy(
    client: TestClient,
) -> None:
    response = upload(
        client,
        strategy="unsupported",
    )

    assert_error(
        response,
        422,
        "VALIDATION_ERROR",
    )


def test_invalid_document_uuid(
    client: TestClient,
) -> None:
    response = client.get(
        "/api/v1/documents/not-a-uuid",
        headers=HEADERS,
    )

    assert_error(
        response,
        422,
        "VALIDATION_ERROR",
    )


@pytest.mark.parametrize(
    "query",
    [
        "limit=0",
        "limit=101",
        "offset=-1",
    ],
)
def test_invalid_pagination(
    client: TestClient,
    query: str,
) -> None:
    response = client.get(
        f"/api/v1/documents?{query}",
        headers=HEADERS,
    )

    assert_error(
        response,
        422,
        "VALIDATION_ERROR",
    )


# ---------------------------------------------
# Upload limits and parser failures
# ---------------------------------------------


def test_file_size_limit(
    tmp_path: Path,
) -> None:
    settings = Settings(
        ingestion_data_dir=tmp_path,
        ingestion_max_file_size_bytes=100,
    )

    with TestClient(create_app(settings)) as client:
        response = upload(
            client,
            content=b"x" * 101,
        )

    assert_error(
        response,
        413,
        "FILE_TOO_LARGE",
    )


def test_corrupt_pdf(
    client: TestClient,
) -> None:
    response = upload(
        client,
        filename="corrupt.pdf",
        content_type="application/pdf",
        content=b"invalid PDF",
    )

    assert_error(
        response,
        422,
        "INVALID_PDF",
    )


def test_temporary_storage_failure(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pipeline = cast(FastAPI, client.app).state.ingestion_pipeline

    def fail(
        *args: object,
        **kwargs: object,
    ) -> Any:
        raise DatabaseBusy("Simulated temporary database failure")

    monkeypatch.setattr(
        pipeline.service,
        "ingest",
        fail,
    )

    response = upload(client)

    assert_error(
        response,
        503,
        "STORAGE_UNAVAILABLE",
    )


# ---------------------------------------------
# Configuration validation
# ---------------------------------------------


def test_invalid_chunk_configuration() -> None:
    with pytest.raises(ValidationError):
        Settings(
            ingestion_chunk_size=100,
            ingestion_chunk_overlap=100,
        )


def test_invalid_upload_limit() -> None:
    with pytest.raises(ValidationError):
        Settings(
            ingestion_max_file_size_bytes=0,
        )


# ---------------------------------------------
# Health and operational metrics
# ---------------------------------------------


@pytest.mark.parametrize(
    "endpoint",
    [
        "/health/live",
        "/health/ready",
        "/api/v1/info",
        "/health",
        "/ready",
        "/version",
        "/metrics",
    ],
)
def test_existing_operational_endpoints(
    client: TestClient,
    endpoint: str,
) -> None:
    response = client.get(endpoint)

    assert response.status_code == 200


def test_readiness_storage_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pipeline = cast(FastAPI, client.app).state.ingestion_pipeline

    def unavailable() -> None:
        raise OSError("Simulated storage failure")

    monkeypatch.setattr(
        pipeline.storage,
        "check_ready",
        unavailable,
    )

    readiness = client.get("/health/ready")

    assert readiness.status_code == 503

    liveness = client.get("/health/live")

    assert liveness.status_code == 200


def test_ingestion_metrics(
    client: TestClient,
) -> None:
    first = upload(client)
    duplicate = upload(client)
    failed = upload(client, content=b"")

    assert first.status_code == 201
    assert duplicate.status_code == 200
    assert failed.status_code == 400

    response = client.get("/metrics")

    assert response.status_code == 200

    metrics = response.text

    assert "ingestion_documents_total" in metrics
    assert "ingestion_failures_total" in metrics
    assert "ingestion_duplicates_total" in metrics
    assert "ingestion_duration_seconds_bucket" in metrics
    assert "ingestion_chunks_per_document_bucket" in metrics
    assert "ingestion_document_size_bytes_bucket" in metrics


@pytest.mark.parametrize(
    "filename", ["../outside.txt", "nested/report.txt", "..\\outside.txt"]
)
def test_day6_unsafe_filename(client: TestClient, filename: str) -> None:
    response = upload(client, filename=filename)
    assert_error(response, 400, "INVALID_DOCUMENT")


@pytest.mark.parametrize("content", [b"\x00binary", b"text\x00payload"])
def test_day6_binary_text(client: TestClient, content: bytes) -> None:
    response = upload(client, content=content)
    assert_error(response, 400, "INVALID_DOCUMENT")


def test_day6_invalid_utf8(client: TestClient) -> None:
    response = upload(client, content=b"\xff\xfe invalid UTF-8")
    assert_error(response, 422, "INVALID_TEXT_ENCODING")


def test_day6_encrypted_pdf(client: TestClient) -> None:
    from io import BytesIO

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("test-password")
    output = BytesIO()
    writer.write(output)
    response = upload(
        client,
        filename="encrypted.pdf",
        content_type="application/pdf",
        content=output.getvalue(),
    )
    assert_error(response, 422, "INVALID_PDF")


def test_day6_blank_pdf(client: TestClient) -> None:
    from io import BytesIO

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    output = BytesIO()
    writer.write(output)
    response = upload(
        client,
        filename="blank.pdf",
        content_type="application/pdf",
        content=output.getvalue(),
    )
    assert_error(response, 422, "OCR_REQUIRED")


def test_day6_pdf_page_limit(tmp_path: Path) -> None:
    from io import BytesIO

    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(2):
        writer.add_blank_page(width=612, height=792)
    output = BytesIO()
    writer.write(output)
    settings = Settings(ingestion_data_dir=tmp_path, ingestion_max_pdf_pages=1)
    with TestClient(create_app(settings)) as client:
        response = upload(
            client,
            filename="too-many-pages.pdf",
            content_type="application/pdf",
            content=output.getvalue(),
        )
    assert_error(response, 422, "PDF_PAGE_LIMIT_EXCEEDED")
