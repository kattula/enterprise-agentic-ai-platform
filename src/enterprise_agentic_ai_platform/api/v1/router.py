from fastapi import APIRouter

from enterprise_agentic_ai_platform.api.routes.documents import (
    router as documents_router,
)
from enterprise_agentic_ai_platform.api.v1.info import (
    router as info_router,
)

from ..routes.inference import router as inference_router
from ..routes.query import router as query_router

router = APIRouter(prefix="/api/v1")

router.include_router(info_router)
router.include_router(documents_router)
router.include_router(query_router)
router.include_router(inference_router)
