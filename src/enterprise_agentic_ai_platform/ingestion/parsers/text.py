from ..models import TextBlock


class TextParser:
    """Parse UTF-8 plain text documents."""

    def parse(self, content: bytes) -> list[TextBlock]:
        text = content.decode("utf-8-sig")

        if not text.strip():
            return []

        return [TextBlock(text=text)]
