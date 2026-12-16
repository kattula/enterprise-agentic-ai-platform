from enterprise_agentic_ai_platform.ingestion.parser_adapter import (
    create_parser_adapter,
)


def test_parser_adapter_text_document() -> None:
    parser = create_parser_adapter(str.strip)

    blocks = list(
        parser(
            b"Enterprise AI Platform",
            "text/plain",
        )
    )

    assert len(blocks) == 1
    assert blocks[0].block_id == "block-0"
    assert blocks[0].text == "Enterprise AI Platform"


def test_parser_adapter_normalizes_text() -> None:
    parser = create_parser_adapter(str.strip)

    blocks = list(
        parser(
            b"  Enterprise AI Platform  ",
            "text/plain",
        )
    )

    assert len(blocks) == 1
    assert blocks[0].text == "Enterprise AI Platform"


def test_parser_adapter_empty_document() -> None:
    parser = create_parser_adapter(str.strip)

    blocks = list(
        parser(
            b"",
            "text/plain",
        )
    )

    assert blocks == []


def test_parser_adapter_discards_empty_normalized_blocks() -> None:
    def normalize(_: str) -> str:
        return ""

    parser = create_parser_adapter(normalize)

    blocks = list(
        parser(
            b"Document content",
            "text/plain",
        )
    )

    assert blocks == []


def test_parser_adapter_html_document() -> None:
    parser = create_parser_adapter(str.strip)

    blocks = list(
        parser(
            b"<p>Enterprise AI Platform</p>",
            "text/html",
        )
    )

    assert len(blocks) >= 1
    assert "Enterprise AI Platform" in blocks[0].text


def test_parser_adapter_custom_normalization() -> None:
    parser = create_parser_adapter(str.upper)

    blocks = list(
        parser(
            b"Enterprise AI Platform",
            "text/plain",
        )
    )

    assert len(blocks) == 1
    assert blocks[0].text == "ENTERPRISE AI PLATFORM"
