import asyncio
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from prometheus_client import Histogram

from enterprise_agentic_ai_platform.api.app import create_app
from enterprise_agentic_ai_platform.core.config import Settings
from enterprise_agentic_ai_platform.core.guardrails import check_query
from enterprise_agentic_ai_platform.observability.integration import install
from enterprise_agentic_ai_platform.observability.logging import (
    JsonFormatter,
    request_id,
)
from enterprise_agentic_ai_platform.observability.metrics import duration, requests
from enterprise_agentic_ai_platform.observability.tracing import provider_for, safe_span


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        ingestion_data_dir=tmp_path,
        observability_enabled=True,
        metrics_enabled=True,
        otel_exporter_otlp_traces_endpoint="",
    )


def test_trace_and_logging(settings: Settings) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    with patch(
        "enterprise_agentic_ai_platform.observability.integration.provider_for",
        return_value=provider,
    ):
        app = create_app(settings)
        install(app, settings)

    @app.get("/probe")
    def probe() -> str:
        check_query("private prompt")
        record = logging.LogRecord("test", 20, "", 1, "request_completed", (), None)
        return JsonFormatter().format(record)

    trace_id = "1" * 32
    with TestClient(app) as client:
        response = client.get(
            "/probe?token=secret",
            headers={
                "traceparent": f"00-{trace_id}-{'2' * 16}-01",
                "X-Request-ID": "req-test",
            },
        )
    assert response.headers["x-request-id"] == "req-test"
    assert response.headers["x-trace-id"] == trace_id
    log = json.loads(response.json())
    assert set(log) == set(
        [
            "timestamp",
            "level",
            "service",
            "logger",
            "message",
            "request_id",
            "trace_id",
            "span_id",
        ]
    )
    assert datetime.fromisoformat(log["timestamp"]).utcoffset() == timedelta()
    assert log["request_id"] == "req-test" and log["trace_id"] == trace_id
    child, server = exporter.get_finished_spans()
    assert child.name == "guardrails.validate" and child.parent == server.context
    assert server.context and log["span_id"] == f"{server.context.span_id:016x}"
    assert "secret" not in safe_span(server).to_json()
    assert "private prompt" not in child.to_json()
    provider.shutdown()


def test_disabled(settings: Settings) -> None:
    settings.observability_enabled = False
    settings.metrics_enabled = False
    with TestClient(create_app(settings)) as client:
        response = client.get("/health/live")
        assert response.json() == {"status": "alive"}
        assert response.headers["x-request-id"]
        assert "x-trace-id" not in response.headers
        assert client.get("/metrics").status_code == 404


def test_metrics(settings: Settings) -> None:
    app = create_app(settings)
    install(app, settings)

    @app.get("/items/{item}")
    def item_route(item: str) -> str:
        if item == "bad":
            raise ValueError("private prompt")
        return "ok"

    with TestClient(app, raise_server_exceptions=False) as client:
        for path, route, status in [
            ("/items/123", "/items/{item}", 200),
            ("/items/bad", "/items/{item}", 500),
            ("/missing", "unmatched", 404),
        ]:
            counter = requests.labels("GET", route, str(status))
            histogram = duration.labels("GET", route)
            before = list(counter.collect())[0].samples[0].value

            def count(histogram: Histogram = histogram) -> float:
                return next(
                    s.value
                    for s in list(histogram.collect())[0].samples
                    if s.name.endswith("_count")
                )

            elapsed = count()
            response = client.get(path)
            assert response.status_code == status
            assert response.headers["x-request-id"] and response.headers["x-trace-id"]
            assert list(counter.collect())[0].samples[0].value == before + 1
            assert count() == elapsed + 1
        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "http_request_duration_seconds_count" in metrics.text
        assert "http_requests_total" in metrics.text
        assert 'route="/metrics"' not in metrics.text
        assert "/items/123" not in metrics.text


def test_isolation(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/concurrent")
    async def concurrent() -> str | None:
        await asyncio.sleep(0)
        return request_id.get()

    async def run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            responses = await asyncio.gather(
                *(
                    client.get("/concurrent", headers={"X-Request-ID": rid})
                    for rid in ("one", "two")
                )
            )
            assert [r.json() for r in responses] == ["one", "two"]
            assert request_id.get() is None

    asyncio.run(run())


def test_redaction() -> None:
    import sys

    try:
        raise ValueError("secret payload")
    except ValueError:
        record = logging.LogRecord(
            "test", 40, "", 1, "Authorization Bearer secret", (), sys.exc_info()
        )
    result = JsonFormatter().format(record)
    assert "secret" not in result
    assert "test_redaction" in result and "ValueError" in result


def test_provider_reuse() -> None:
    assert provider_for("test", "") is provider_for("test", "")


def test_offline_agent_and_error(settings: Settings) -> None:
    from unittest.mock import Mock

    from enterprise_agentic_ai_platform.agentic import AgentService
    from enterprise_agentic_ai_platform.observability.tracing import trace_job

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    backend = Mock()
    backend.retrieve.side_effect = RuntimeError("private data")
    with (
        patch(
            "enterprise_agentic_ai_platform.observability.tracing.provider_for",
            return_value=provider,
        ),
        trace_job(settings),
    ):
        assert AgentService(backend).run("Find notes", tenant_id="alpha").error
    spans = {s.name: s for s in exporter.get_finished_spans()}
    for name in ["agent.route", "agent.tool.execute"]:
        assert spans[name].parent == spans["platform.job"].context
    failed = spans["agent.tool.execute"]
    assert failed.status.is_ok is False
    assert failed.attributes and failed.attributes["error.type"] == "RuntimeError"
    assert "private data" not in failed.to_json()
    provider.shutdown()


def test_disabled_ignores_ambient_trace(settings: Settings) -> None:
    settings.observability_enabled = False
    provider = TracerProvider()
    with (
        provider.get_tracer(__name__).start_as_current_span("caller"),
        TestClient(create_app(settings)) as client,
    ):
        response = client.get("/health/live", headers={"X-Request-ID": "bad id"})
        assert response.headers["x-request-id"].startswith("req-")
        assert "x-trace-id" not in response.headers
    provider.shutdown()


def test_mounted_scrape_excluded(settings: Settings) -> None:
    from fastapi import FastAPI

    parent = FastAPI()
    parent.mount("/platform", create_app(settings))
    with TestClient(parent) as client:
        for _ in range(2):
            response = client.get("/platform/metrics")
            assert response.status_code == 200
            assert 'route="/metrics"' not in response.text
