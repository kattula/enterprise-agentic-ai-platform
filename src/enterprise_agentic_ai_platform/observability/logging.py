import json
import logging
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from threading import Lock

from .tracing import trace_ids

request_id = ContextVar[str | None]("request_id", default=None)
_lock = Lock()

# Only fixed application events are emitted. Never interpolate log arguments.
_EVENTS = {
    "Platform starting",
    "Ingestion pipeline initialized",
    "Platform ready",
    "Platform stopped",
    "Application foundation initialized",
    "document_operation_failed",
    "document_upload_finished",
    "Cross-encoder unavailable, fallback disabled",
    "Cross-encoder unavailable, falling back to RRF order",
    "request_completed",
    "request_failed",
    "inference_finished",
}


class ServerFilter(logging.Filter):
    """Preserve Uvicorn startup diagnostics without printing error details."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info or record.levelno >= logging.WARNING:
            record.msg = (
                "Server error" if record.levelno >= logging.ERROR else "Server warning"
            )
            if (
                record.args
                and isinstance(record.args, tuple)
                and isinstance(record.args[0], OSError)
            ):
                record.msg = f"Server OS error (errno {record.args[0].errno})"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
        return True


class JsonFormatter(logging.Formatter):
    def __init__(
        self, service: str = "enterprise-agentic-ai-platform", mode: str = "json"
    ):
        super().__init__()
        self.service = service
        self.mode = mode

    def format(self, record: logging.LogRecord) -> str:
        trace_id, span_id = trace_ids()
        message = (
            record.msg
            if isinstance(record.msg, str) and record.msg in _EVENTS
            else "[redacted]"
        )
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "service": self.service,
            "logger": record.name,
            "message": message,
            "request_id": request_id.get(),
            "trace_id": trace_id,
            "span_id": span_id,
        }
        if message == "inference_finished":
            for field in (
                "profile",
                "selected_provider",
                "model_alias",
                "attempt_count",
                "fallback_used",
                "latency_ms",
                "error_type",
            ):
                payload[field] = getattr(record, field, None)
        if record.exc_info and record.exc_info[0]:
            frames = traceback.extract_tb(record.exc_info[2])
            payload["exception"] = (
                record.exc_info[0].__name__
                + " "
                + " ".join(f"{frame.name}:{frame.lineno}" for frame in frames)
            )
        if self.mode == "text":
            return " ".join(f"{k}={v}" for k, v in payload.items())
        return json.dumps(payload)


def configure_logging(
    level: str = "INFO",
    service: str = "enterprise-agentic-ai-platform",
    mode: str = "json",
) -> None:
    with _lock:
        logger = logging.getLogger("enterprise_agentic_ai_platform")
        if any(h.name == "platform" for h in logger.handlers):
            return
        handler = logging.StreamHandler()
        handler.name = "platform"
        handler.setFormatter(JsonFormatter(service, mode))
        logger.addHandler(handler)
        logger.setLevel(level)
        logger.propagate = False
        # Uvicorn access lines contain raw URLs and error lines may include payloads.
        logging.getLogger("uvicorn.access").disabled = True
        for existing in logging.getLogger("uvicorn").handlers:
            existing.addFilter(ServerFilter())
