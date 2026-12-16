from io import BytesIO

from pypdf import PdfReader

from ..models import TextBlock


class PDFParser:
    def parse(self, content: bytes) -> list[TextBlock]:
        reader = PdfReader(BytesIO(content))

        blocks: list[TextBlock] = []

        for page_number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""

            if text.strip():
                blocks.append(
                    TextBlock(
                        text=text,
                        page_number=page_number,
                    )
                )

        return blocks
