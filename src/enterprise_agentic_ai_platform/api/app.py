import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version

from fastapi import FastAPI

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

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:

    settings = app.state.settings

    logging.basicConfig(level=settings.log_level)
    logger.setLevel(settings.log_level)

    app.state.ready = False

    logger.info("Platform starting")

    # Future initialization:
    # Database connections
    # Vector database clients
    # Embedding models
    # LLM clients
    # Agent execution services

    app.state.ready = True

    logger.info("Platform ready")

    try:
        yield
    finally:
        app.state.ready = False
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
    app.state.ready = False

    app.include_router(health_router)
    app.include_router(api_v1_router)

    return app
