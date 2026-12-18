from prometheus_client import Counter, Histogram
from starlette.types import Scope

requests = Counter(
    "http_requests_total", "Completed HTTP requests", ["method", "route", "status_code"]
)
duration = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "route"],
)


def observe(scope: Scope, status: int, elapsed: float) -> None:
    route = getattr(scope.get("route"), "path", None) or "unmatched"
    if route == "/metrics":
        return
    method = scope["method"]
    if method not in {
        "GET",
        "HEAD",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "OPTIONS",
        "TRACE",
        "CONNECT",
    }:
        method = "OTHER"
    requests.labels(method, route, str(status)).inc()
    duration.labels(method, route).observe(elapsed)
