from functools import lru_cache

from fastapi import APIRouter, Request

from ...core.guardrails import check_query
from ...inference.contracts import (
    ConfigurationError,
    DeadlineExceeded,
    InferenceError,
    InferenceRequest,
    InferenceResponse,
    ProviderTimeout,
)
from ...inference.gateway import InferenceGateway
from ...inference.routing import load_router
from ..auth import TenantDependency
from ..errors import ApiError

router = APIRouter(tags=["Inference"])


@lru_cache(maxsize=1)
def gateway() -> InferenceGateway:
    try:
        return InferenceGateway(load_router())
    except ConfigurationError:
        raise ApiError(503, "INFERENCE_UNAVAILABLE", "Inference unavailable.") from None


@router.post("/inference/generate")
async def generate(
    body: InferenceRequest,
    request: Request,
    context: TenantDependency,
) -> InferenceResponse:
    try:
        check_query(
            "\n".join(m.content for m in body.messages),
            request.app.state.settings.max_query_length,
        )
    except ValueError:
        raise ApiError(422, "INVALID_QUERY", "Invalid messages.") from None
    try:
        return await gateway().generate(body, context)
    except (DeadlineExceeded, ProviderTimeout):
        raise ApiError(504, "UPSTREAM_TIMEOUT", "Inference timed out.") from None
    except InferenceError:
        raise ApiError(502, "INFERENCE_FAILED", "Inference failed.") from None
