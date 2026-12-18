from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from threading import Lock

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExportResult

from ..core.config import Settings

# Scope SDK selection to each application, including threadpool work.
active_tracer = ContextVar[trace.Tracer | None]("platform_tracer", default=None)
_providers: dict[tuple[str, str], TracerProvider] = {}
_lock = Lock()


def trace_ids() -> tuple[str | None, str | None]:
    if active_tracer.get() is None:
        return None, None
    context = trace.get_current_span().get_span_context()
    if context.is_valid:
        return trace.format_trace_id(context.trace_id), trace.format_span_id(
            context.span_id
        )
    return None, None


def safe_span(span: ReadableSpan) -> ReadableSpan:
    # Auto-instrumentation can attach URLs, exception messages and stack frames.
    keys = {
        "http.method",
        "http.request.method",
        "http.route",
        "http.status_code",
        "http.response.status_code",
        "component",
        "operation",
        "result_count",
        "error.type",
    }
    return ReadableSpan(
        name=span.name,
        context=span.context,
        parent=span.parent,
        resource=span.resource,
        kind=span.kind,
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
        status=trace.Status(span.status.status_code),
        attributes={k: v for k, v in (span.attributes or {}).items() if k in keys},
    )


class SafeExporter(OTLPSpanExporter):
    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return super().export([safe_span(span) for span in spans])


def provider_for(service: str, endpoint: str) -> TracerProvider:
    with _lock:
        key = service, endpoint
        if key not in _providers:
            provider = TracerProvider(resource=Resource({"service.name": service}))
            if endpoint:
                exporter = SafeExporter(endpoint=endpoint, timeout=2)
                provider.add_span_processor(BatchSpanProcessor(exporter))
            _providers[key] = provider
        return _providers[key]


def operation[**P, T](name: str) -> Callable[[Callable[P, T]], Callable[P, T]]:
    component, _, stage = name.partition(".")

    def decorate(fn: Callable[P, T]) -> Callable[P, T]:
        @wraps(fn)
        def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
            tracer = active_tracer.get()
            if tracer is None:
                return fn(*args, **kwargs)
            with tracer.start_as_current_span(
                name,
                attributes={"component": component, "operation": stage},
                record_exception=False,
                set_status_on_exception=False,
            ) as span:
                try:
                    result = fn(*args, **kwargs)
                except Exception as error:
                    kind = type(error).__name__
                    span.set_attribute("error.type", kind)
                    span.set_status(trace.StatusCode.ERROR)
                    span.add_event("exception", {"exception.type": kind})
                    raise
                if isinstance(result, list) and stage != "embed":
                    span.set_attribute("result_count", len(result))
                return result

        return wrapped

    return decorate


@contextmanager
def trace_job(settings: Settings) -> Iterator[None]:
    """Group operations in a trusted offline job under one parent."""
    if not settings.observability_enabled:
        yield
        return
    tracer = provider_for(
        settings.otel_service_name, settings.otel_exporter_otlp_traces_endpoint
    ).get_tracer(__name__)
    token = active_tracer.set(tracer)
    try:
        with tracer.start_as_current_span(
            "platform.job", record_exception=False, set_status_on_exception=False
        ) as span:
            try:
                yield
            except Exception as error:
                span.set_status(trace.StatusCode.ERROR)
                span.set_attribute("error.type", type(error).__name__)
                raise
    finally:
        active_tracer.reset(token)
