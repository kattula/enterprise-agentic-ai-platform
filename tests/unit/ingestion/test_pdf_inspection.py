from io import BytesIO

import pytest
from pypdf import PdfWriter

from enterprise_agentic_ai_platform.ingestion.service import (
    inspect_pdf,
)
from enterprise_agentic_ai_platform.ingestion.storage.contracts import (
    PermanentIngestionError,
)


def build_pdf(
    pages: int,
    *,
    encrypted: bool = False,
) -> bytes:
    writer = PdfWriter()

    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)

    if encrypted:
        writer.encrypt("test-password")

    buffer = BytesIO()
    writer.write(buffer)

    return buffer.getvalue()


def test_valid_pdf_page_count() -> None:
    assert inspect_pdf(build_pdf(3), max_pages=200) == 3


def test_pdf_at_page_limit() -> None:
    assert inspect_pdf(build_pdf(2), max_pages=2) == 2


def test_pdf_page_limit_exceeded() -> None:
    with pytest.raises(
        PermanentIngestionError,
        match="pdf_page_limit_exceeded",
    ):
        inspect_pdf(build_pdf(3), max_pages=2)


def test_empty_pdf() -> None:
    with pytest.raises(
        PermanentIngestionError,
        match="empty_document",
    ):
        inspect_pdf(build_pdf(0), max_pages=200)


def test_encrypted_pdf() -> None:
    with pytest.raises(
        PermanentIngestionError,
        match="encrypted_pdf",
    ):
        inspect_pdf(
            build_pdf(1, encrypted=True),
            max_pages=200,
        )


def test_corrupt_pdf() -> None:
    with pytest.raises(
        PermanentIngestionError,
        match="corrupt_pdf",
    ):
        inspect_pdf(b"Invalid PDF", max_pages=200)
