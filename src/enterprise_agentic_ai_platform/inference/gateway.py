import asyncio
import logging
from contextlib import nullcontext
from time import monotonic

from opentelemetry import trace

from ..core.guardrails import check_output
from ..core.identity import TenantScope
from ..observability.tracing import active_tracer
from .contracts import (
    CandidatesExhausted,
    DeadlineExceeded,
    InferenceError,
    InferenceRequest,
    InferenceResponse,
    PermanentError,
    ProviderTimeout,
    TransientError,
)
from .routing import ModelRouter

logger = logging.getLogger(__name__)


class InferenceGateway:
    def __init__(self, router: ModelRouter):
        self.router = router

    async def generate(
        self, request: InferenceRequest, context: TenantScope
    ) -> InferenceResponse:
        policy = self.router.policy
        start = monotonic()
        deadline = asyncio.get_running_loop().time() + policy.deadline_seconds
        attempts = 0
        error_type = "none"
        tracer = active_tracer.get()
        with (
            tracer.start_as_current_span(
                "inference.generate",
                record_exception=False,
                set_status_on_exception=False,
            )
            if tracer
            else nullcontext()
        ) as span:
            try:
                async with asyncio.timeout_at(deadline):
                    for index, candidate in enumerate(
                        self.router.resolve(request.profile)
                    ):
                        for retry in range(policy.attempts):
                            if retry:
                                await asyncio.sleep(
                                    min(2, policy.backoff_seconds * 2 ** (retry - 1))
                                )
                            if asyncio.get_running_loop().time() >= deadline:
                                raise TimeoutError
                            attempts += 1
                            try:
                                async with asyncio.timeout(policy.attempt_seconds):
                                    result = await candidate.provider.generate(
                                        request, candidate.model, context
                                    )
                            except (TimeoutError, TransientError) as exc:
                                error_type = (
                                    "timeout"
                                    if isinstance(exc, (TimeoutError, ProviderTimeout))
                                    else "transient"
                                )
                                if (
                                    retry + 1 == policy.attempts
                                    and error_type not in policy.fallback_on
                                ):
                                    if isinstance(exc, TimeoutError):
                                        raise ProviderTimeout from None
                                    raise
                                continue
                            try:
                                if asyncio.get_running_loop().time() >= deadline:
                                    raise DeadlineExceeded
                                check_output(result.text)
                            except ValueError:
                                raise PermanentError from None
                            return InferenceResponse(
                                text=result.text,
                                usage=result.usage,
                                profile=request.profile,
                                selected_provider=candidate.name,
                                model=candidate.model,
                                attempt_count=attempts,
                                retry_count=attempts - index - 1,
                                fallback_used=index > 0,
                                latency_ms=(monotonic() - start) * 1000,
                            )
                    raise CandidatesExhausted(attempts)
            except (TimeoutError, InferenceError) as error:
                error_type = (
                    "DeadlineExceeded"
                    if isinstance(error, TimeoutError)
                    else type(error).__name__
                )
                if span:
                    span.set_attribute("error.type", error_type)
                    span.set_status(trace.StatusCode.ERROR)
                if isinstance(error, TimeoutError):
                    raise DeadlineExceeded from None
                raise
            finally:
                logger.info(
                    "inference_finished",
                    extra=dict(
                        profile=request.profile,
                        selected_provider=candidate.name,
                        model_alias=request.profile,
                        attempt_count=attempts,
                        fallback_used=index > 0,
                        latency_ms=round((monotonic() - start) * 1000, 2),
                        error_type=error_type,
                    ),
                )
