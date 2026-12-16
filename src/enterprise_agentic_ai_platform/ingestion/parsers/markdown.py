from ..models import TextBlock
from .text import TextParser


class MarkdownParser:
    """Parse Markdown while preserving document structure."""

    def parse(self, content: bytes) -> list[TextBlock]:
        return TextParser().parse(content)
