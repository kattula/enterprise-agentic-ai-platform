from io import BytesIO

from pypdf import PdfWriter

from enterprise_agentic_ai_platform.ingestion.parsers.html import HTMLParser
from enterprise_agentic_ai_platform.ingestion.parsers.markdown import MarkdownParser
from enterprise_agentic_ai_platform.ingestion.parsers.pdf import PDFParser
from enterprise_agentic_ai_platform.ingestion.parsers.registry import PARSERS
from enterprise_agentic_ai_platform.ingestion.parsers.text import TextParser


def test_text_parser() -> None:
    blocks = TextParser().parse(b"Enterprise AI Platform")

    assert len(blocks) == 1
    assert blocks[0].text == "Enterprise AI Platform"


def test_text_parser_unicode() -> None:
    content = "Artificial Intelligence – Document Processing"

    blocks = TextParser().parse(content.encode("utf-8"))

    assert len(blocks) == 1
    assert blocks[0].text == content


def test_text_parser_empty_content() -> None:
    blocks = TextParser().parse(b"")

    assert not any(block.text.strip() for block in blocks)


def test_text_parser_whitespace_content() -> None:
    blocks = TextParser().parse(b"   \n\t")

    assert not any(block.text.strip() for block in blocks)


def test_markdown_parser() -> None:
    content = b"# Introduction\n\nEnterprise AI Platform"

    blocks = MarkdownParser().parse(content)

    text = "\n".join(block.text for block in blocks)

    assert "Introduction" in text
    assert "Enterprise AI Platform" in text


def test_markdown_parser_empty_content() -> None:
    blocks = MarkdownParser().parse(b"")

    assert not any(block.text.strip() for block in blocks)


def test_html_parser() -> None:
    content = b"""
    <html>
        <body>
            <h1>Enterprise AI</h1>
            <p>Document ingestion platform</p>
        </body>
    </html>
    """

    blocks = HTMLParser().parse(content)

    text = "\n".join(block.text for block in blocks)

    assert "Enterprise AI" in text
    assert "Document ingestion platform" in text
    assert "<h1>" not in text


def test_html_parser_ignores_script_and_style() -> None:
    content = b"""
    <html>
        <head>
            <style>body {color: red;}</style>
        </head>
        <body>
            <script>alert("hidden");</script>
            <p>Visible content</p>
        </body>
    </html>
    """

    blocks = HTMLParser().parse(content)

    text = "\n".join(block.text for block in blocks)

    assert "Visible content" in text
    assert "alert" not in text
    assert "color" not in text


def test_html_parser_empty_content() -> None:
    blocks = HTMLParser().parse(b"")

    assert not any(block.text.strip() for block in blocks)


def test_html_parser_entities() -> None:
    content = b"<p>AI &amp; Machine Learning</p>"

    blocks = HTMLParser().parse(content)

    text = "\n".join(block.text for block in blocks)

    assert "AI & Machine Learning" in text


def test_pdf_parser_blank_page() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)

    buffer = BytesIO()
    writer.write(buffer)

    blocks = PDFParser().parse(buffer.getvalue())

    assert not any(block.text.strip() for block in blocks)


def test_parser_registry() -> None:
    assert isinstance(PARSERS[".txt"], TextParser)
    assert isinstance(PARSERS[".md"], MarkdownParser)
    assert isinstance(PARSERS[".html"], HTMLParser)
    assert isinstance(PARSERS[".htm"], HTMLParser)
    assert isinstance(PARSERS[".pdf"], PDFParser)
