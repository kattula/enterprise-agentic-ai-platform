from fastapi import APIRouter

from enterprise_agentic_ai_platform.api.v1.info import (
    router as info_router,
)

router = APIRouter(prefix="/api/v1")

router.include_router(info_router)
