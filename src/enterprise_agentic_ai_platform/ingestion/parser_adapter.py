from collections.abc import Callable

from enterprise_agentic_ai_platform.observability.tracing import operation

from .chunking import SourceBlock
from .parsers.registry import PARSERS
from .service import Parser
from .storage.local import SUPPORTED_CONTENT_TYPES


def create_parser_adapter(
    normalize: Callable[[str], str],
) -> Parser:
    @operation("ingestion.parse")
    def parse(
        content: bytes,
        content_type: str,
    ) -> list[SourceBlock]:
        extension = "." + SUPPORTED_CONTENT_TYPES[content_type]

        parser = PARSERS[extension]

        parsed_blocks = parser.parse(content)

        blocks: list[SourceBlock] = []

        for index, block in enumerate(parsed_blocks):
            normalized = normalize(block.text)

            if not normalized:
                continue

            blocks.append(
                SourceBlock(
                    block_id=f"block-{index}",
                    text=normalized,
                    page=block.page_number,
                    section=block.section,
                )
            )

        return blocks

    return parse
