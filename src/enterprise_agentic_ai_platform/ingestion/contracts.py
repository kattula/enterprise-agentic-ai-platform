from typing import Protocol

from .models import Chunk, Document, TextBlock


class DocumentParser(Protocol):
    def parse(self, content: bytes) -> list[TextBlock]: ...


class Chunker(Protocol):
    def chunk(
        self,
        document: Document,
        blocks: list[TextBlock],
    ) -> list[Chunk]: ...


class DocumentRepository(Protocol):
    def get_by_hash(
        self,
        tenant_id: str,
        content_hash: str,
    ) -> Document | None: ...

    def save_document(self, document: Document) -> None: ...

    def complete_ingestion(
        self,
        document: Document,
        chunks: list[Chunk],
    ) -> None: ...
