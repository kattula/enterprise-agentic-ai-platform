from html.parser import HTMLParser as BaseHTMLParser

from ..models import TextBlock


class _HTMLTextExtractor(BaseHTMLParser):
    """Extract visible document text from HTML."""

    IGNORED_TAGS = {
        "head",
        "script",
        "style",
        "noscript",
        "template",
    }

    BLOCK_TAGS = {
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "p",
        "div",
        "section",
        "article",
        "li",
        "br",
        "blockquote",
        "pre",
        "tr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ignored_depth = 0

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag in self.IGNORED_TAGS:
            self.ignored_depth += 1

        if self.ignored_depth == 0 and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.IGNORED_TAGS:
            self.ignored_depth = max(0, self.ignored_depth - 1)
            return

        if self.ignored_depth == 0 and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.ignored_depth == 0:
            self.parts.append(data)

    def get_text(self) -> str:
        lines = "".join(self.parts).splitlines()

        return "\n".join(" ".join(line.split()) for line in lines if line.strip())


class HTMLParser:
    """Parse HTML documents into clean text blocks."""

    def parse(self, content: bytes) -> list[TextBlock]:
        extractor = _HTMLTextExtractor()
        extractor.feed(content.decode("utf-8-sig"))
        extractor.close()

        text = extractor.get_text()

        if not text:
            return []

        return [TextBlock(text=text)]
