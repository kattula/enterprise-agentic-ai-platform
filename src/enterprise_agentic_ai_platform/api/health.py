from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ..ingestion.pipeline import IngestionPipeline

router = APIRouter(
    prefix="/health",
    tags=["Health"],
)


class HealthResponse(BaseModel):
    status: Literal["alive", "ready", "not_ready"]


@router.get("/live", response_model=HealthResponse)
async def liveness() -> HealthResponse:
    return HealthResponse(status="alive")


@router.get(
    "/ready",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse}},
)
async def readiness(
    request: Request,
    response: Response,
) -> HealthResponse:

    if not await run_in_threadpool(_week3_storage_ready, request):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(status="not_ready")

    return HealthResponse(status="ready")


def ingestion_is_ready(
    request: Request,
) -> bool:
    if not getattr(
        request.app.state,
        "ready",
        False,
    ):
        return False

    pipeline = getattr(
        request.app.state,
        "ingestion_pipeline",
        None,
    )

    if not isinstance(
        pipeline,
        IngestionPipeline,
    ):
        return False

    try:
        pipeline.check_ready()

    except Exception:
        return False

    return True


def _week3_storage_ready(request: Request) -> bool:
    if not getattr(request.app.state, "ready", False):
        return False

    pipeline = getattr(
        request.app.state,
        "ingestion_pipeline",
        None,
    )

    if pipeline is None:
        return False

    try:
        pipeline.check_ready()
    except Exception:
        return False

    return True
