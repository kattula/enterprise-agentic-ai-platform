"""FastAPI integration."""

import logging
import re
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.trace import Tracer
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..core.config import Settings
from .logging import configure_logging, request_id
from .metrics import observe
from .tracing import active_tracer, provider_for, trace_ids

logger = logging.getLogger(__name__)


class RequestMiddleware:
    def __init__(self, app: ASGIApp, tracer: Tracer | None, metrics: bool):
        self.app = app
        self.tracer = tracer
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("platform.observed"):
            await self.app(scope, receive, send)
            return
        scope["platform.observed"] = True
        start = perf_counter()
        incoming = Headers(scope=scope).get("x-request-id", "")
        rid = (
            incoming
            if re.fullmatch(r"[a-zA-Z0-9._-]{1,64}", incoming)
            else f"req-{uuid4().hex}"
        )
        scope.setdefault("state", {})["request_id"] = rid
        token = request_id.set(rid)
        tracer_token = active_tracer.set(self.tracer)
        headers = {"X-Request-ID": rid}
        trace_id, _ = trace_ids()
        if trace_id:
            headers["X-Trace-ID"] = trace_id
        scope["platform.headers"] = headers
        status = 500

        async def respond(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message).update(headers)
            await send(message)

        try:
            await self.app(scope, receive, respond)
        except Exception:
            logger.exception("request_failed")
            raise
        else:
            logger.info("request_completed")
        finally:
            active_tracer.reset(tracer_token)
            request_id.reset(token)
            if self.metrics:
                observe(scope, status, perf_counter() - start)


def install(app: FastAPI, settings: Settings) -> None:
    if getattr(app.state, "observability_installed", False):
        return
    configure_logging(
        settings.log_level, settings.otel_service_name, settings.log_format
    )
    provider = None
    tracer = None
    if settings.observability_enabled:
        provider = provider_for(
            settings.otel_service_name, settings.otel_exporter_otlp_traces_endpoint
        )
        tracer = provider.get_tracer(__name__)
    app.add_middleware(
        RequestMiddleware, tracer=tracer, metrics=settings.metrics_enabled
    )

    # Wrap request handling so the server span is current when IDs are bound.
    if provider is not None:
        FastAPIInstrumentor.instrument_app(
            app, tracer_provider=provider, exclude_spans=["send", "receive"]
        )

    # Starlette creates unhandled 500 responses outside user middleware.
    @app.exception_handler(Exception)
    async def internal_error(request: Request, error: Exception) -> Response:
        return PlainTextResponse(
            "Internal Server Error", 500, headers=request.scope.get("platform.headers")
        )

    if settings.metrics_enabled:

        @app.get("/metrics", include_in_schema=False)
        def metrics() -> Response:
            return Response(
                generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST}
            )

    app.state.observability_installed = True
