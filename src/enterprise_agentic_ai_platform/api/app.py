import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version

from fastapi import FastAPI, Response
from fastapi.routing import APIRoute
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    generate_latest,
)
from starlette.concurrency import run_in_threadpool

from enterprise_agentic_ai_platform.api.errors import (
    register_error_handlers,
)
from enterprise_agentic_ai_platform.api.health import (
    router as health_router,
)
from enterprise_agentic_ai_platform.api.v1.router import (
    router as api_v1_router,
)
from enterprise_agentic_ai_platform.core.config import (
    Settings,
    get_settings,
)
from enterprise_agentic_ai_platform.ingestion.chunking import (
    ChunkingConfig,
)
from enterprise_agentic_ai_platform.ingestion.normalization import (
    normalize_text,
)
from enterprise_agentic_ai_platform.ingestion.parser_adapter import (
    create_parser_adapter,
)
from enterprise_agentic_ai_platform.ingestion.pipeline import (
    IngestionPipeline,
)
from enterprise_agentic_ai_platform.ingestion.service import (
    IngestionService,
)
from enterprise_agentic_ai_platform.ingestion.storage.local import (
    LocalFileStorage,
)
from enterprise_agentic_ai_platform.ingestion.storage.repository import (
    SQLiteDocumentRepository,
)
from enterprise_agentic_ai_platform.retrieval.reranker import CrossEncoderReranker

logger = logging.getLogger(__name__)


def build_ingestion_pipeline(
    settings: Settings,
) -> IngestionPipeline:
    storage = LocalFileStorage(
        settings.ingestion_data_dir,
    )

    repository = SQLiteDocumentRepository(
        storage.root / "ingestion.db",
        max_retries=settings.ingestion_max_retries,
    )

    parser = create_parser_adapter(normalize_text)

    default_config = ChunkingConfig(
        strategy=settings.ingestion_chunking_strategy,
        chunk_size=settings.ingestion_chunk_size,
        overlap=settings.ingestion_chunk_overlap,
        min_chunk_size=min(
            100,
            settings.ingestion_chunk_size,
        ),
        max_chunks_per_document=settings.ingestion_max_chunks,
    )

    service = IngestionService(
        repository,
        storage,
        parser,
        max_upload_bytes=settings.ingestion_max_file_size_bytes,
        max_pdf_pages=settings.ingestion_max_pdf_pages,
    )

    return IngestionPipeline(
        service,
        repository,
        storage,
        default_config,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.state.settings

    logging.basicConfig(level=settings.log_level)
    logger.setLevel(settings.log_level)

    app.state.ready = False
    app.state.ingestion_pipeline = None

    logger.info("Platform starting")

    try:
        pipeline = await run_in_threadpool(
            build_ingestion_pipeline,
            settings,
        )

        await run_in_threadpool(pipeline.check_ready)

        app.state.ingestion_pipeline = pipeline
        app.state.ready = True

        logger.info("Ingestion pipeline initialized")
        logger.info("Platform ready")

        yield

    finally:
        app.state.ready = False
        app.state.ingestion_pipeline = None

        logger.info("Platform stopped")


def create_app(settings: Settings | None = None) -> FastAPI:

    config = settings if settings is not None else get_settings()

    app = FastAPI(
        title=config.app_name,
        version=version("enterprise-agentic-ai-platform"),
        debug=config.debug,
        lifespan=lifespan,
        docs_url="/docs" if config.docs_enabled else None,
        redoc_url="/redoc" if config.docs_enabled else None,
        openapi_url=("/openapi.json" if config.docs_enabled else None),
    )

    app.state.settings = config
    app.state.reranker = (
        CrossEncoderReranker(config) if config.reranker_enabled else None
    )
    app.state.ready = False

    app.include_router(health_router)
    app.include_router(api_v1_router)

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(
            content=generate_latest(),
            headers={
                "Content-Type": CONTENT_TYPE_LATEST,
            },
        )

    register_error_handlers(app)

    # Week 3 operational aliases
    from enterprise_agentic_ai_platform.api.health import router as alias_live_router
    from enterprise_agentic_ai_platform.api.health import router as alias_ready_router
    from enterprise_agentic_ai_platform.api.v1.info import router as alias_info_router

    for alias_router, original_path, alias_path in (
        (alias_live_router, "/health/live", "/health"),
        (alias_ready_router, "/health/ready", "/ready"),
        (alias_info_router, "/info", "/version"),
    ):
        if any(getattr(item, "path", None) == alias_path for item in app.routes):
            continue

        for alias_route in alias_router.routes:
            if isinstance(alias_route, APIRoute) and alias_route.path == original_path:
                app.add_api_route(
                    alias_path,
                    alias_route.endpoint,
                    methods=["GET"],
                    response_model=alias_route.response_model,
                    status_code=alias_route.status_code,
                    include_in_schema=False,
                )
                break

    return app


def add_endpoint_alias(
    app: FastAPI,
    existing_path: str,
    alias_path: str,
) -> None:
    for route in app.routes:
        if isinstance(route, APIRoute) and route.path == alias_path:
            return

    for route in app.routes:
        if (
            isinstance(route, APIRoute)
            and route.path == existing_path
            and "GET" in (route.methods or set())
        ):
            app.add_api_route(
                alias_path,
                route.endpoint,
                methods=["GET"],
                response_model=route.response_model,
                status_code=route.status_code,
                include_in_schema=False,
            )

            return
