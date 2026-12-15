from importlib.metadata import version
from typing import cast

from fastapi import APIRouter, Request
from pydantic import BaseModel

from enterprise_agentic_ai_platform.core.config import Settings

router = APIRouter(tags=["Platform"])


class PlatformInfo(BaseModel):
    name: str
    version: str
    environment: str


@router.get("/info", response_model=PlatformInfo)
async def platform_info(request: Request) -> PlatformInfo:

    settings = cast(Settings, request.app.state.settings)

    return PlatformInfo(
        name=settings.app_name,
        version=version("enterprise-agentic-ai-platform"),
        environment=settings.environment,
    )
