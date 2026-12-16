from ..contracts import DocumentParser
from .html import HTMLParser
from .markdown import MarkdownParser
from .pdf import PDFParser
from .text import TextParser

PARSERS: dict[str, DocumentParser] = {
    ".pdf": PDFParser(),
    ".txt": TextParser(),
    ".md": MarkdownParser(),
    ".html": HTMLParser(),
    ".htm": HTMLParser(),
}
