import json
from dataclasses import dataclass, replace
from time import perf_counter

from ..core.config import Settings
from .chunking import ChunkingConfig, StrategyName
from .service import IngestionService, Parser
from .storage import (
    ChunkRecord,
    DocumentNotFound,
    DocumentRecord,
    DocumentRepository,
    FileStorage,
    LocalFileStorage,
    SQLiteDocumentRepository,
)
from .storage.local import validate_tenant_id


@dataclass(frozen=True, slots=True)
class PipelineResult:
    document: DocumentRecord
    duplicate: bool
    page_count: int | None
    chunk_count: int
    processing_time_ms: float


class IngestionPipeline:
    def __init__(
        self,
        service: IngestionService,
        repository: DocumentRepository,
        storage: FileStorage,
        default_config: ChunkingConfig,
    ) -> None:
        self.service = service
        self.repository = repository
        self.storage = storage
        self.default_config = default_config

    def ingest(
        self,
        *,
        tenant_id: str,
        filename: str,
        content_type: str,
        content: bytes,
        strategy: StrategyName | None = None,
    ) -> PipelineResult:
        started = perf_counter()

        config = self.default_config

        if strategy is not None:
            config = replace(
                config,
                strategy=strategy,
            )

        result = self.service.ingest(
            tenant_id=tenant_id,
            filename=filename,
            content_type=content_type,
            content=content,
            config=config,
        )

        metadata = json.loads(result.document.metadata_json)

        page_count = metadata.get("page_count")

        chunk_count = metadata.get("chunk_count")

        # Compatibility with documents created on Day 4.
        if chunk_count is None:
            chunk_count = self.repository.count_chunks(
                tenant_id,
                result.document.document_id,
            )

        return PipelineResult(
            document=result.document,
            duplicate=result.deduplicated,
            page_count=(int(page_count) if page_count is not None else None),
            chunk_count=int(chunk_count),
            processing_time_ms=round(
                (perf_counter() - started) * 1000,
                3,
            ),
        )

    def get_document(
        self,
        tenant_id: str,
        document_id: str,
    ) -> DocumentRecord:
        validate_tenant_id(tenant_id)

        document = self.repository.get(
            tenant_id,
            document_id,
        )

        if document is None:
            raise DocumentNotFound(document_id)

        return document

    def list_documents(
        self,
        tenant_id: str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> list[DocumentRecord]:
        validate_tenant_id(tenant_id)

        return self.repository.list_documents(
            tenant_id,
            limit=limit,
            offset=offset,
        )

    def list_chunks(
        self,
        tenant_id: str,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ChunkRecord]:
        validate_tenant_id(tenant_id)

        return self.repository.list_chunks_page(
            tenant_id,
            document_id,
            limit=limit,
            offset=offset,
        )

    def check_ready(self) -> None:
        self.storage.check_ready()
        self.repository.check_ready()


def build_pipeline(
    settings: Settings,
    parser: Parser,
) -> IngestionPipeline:
    storage = LocalFileStorage(settings.ingestion_data_dir)

    repository = SQLiteDocumentRepository(
        settings.ingestion_data_dir / "ingestion.db",
        max_retries=settings.ingestion_max_retries,
    )

    service = IngestionService(
        repository,
        storage,
        parser,
        max_upload_bytes=(settings.ingestion_max_file_size_bytes),
        max_pdf_pages=settings.ingestion_max_pdf_pages,
    )

    default_config = ChunkingConfig(
        strategy=settings.ingestion_chunking_strategy,
        chunk_size=settings.ingestion_chunk_size,
        overlap=settings.ingestion_chunk_overlap,
        min_chunk_size=(settings.ingestion_min_chunk_size),
        max_chunks_per_document=(settings.ingestion_max_chunks),
    )

    return IngestionPipeline(
        service,
        repository,
        storage,
        default_config,
    )
