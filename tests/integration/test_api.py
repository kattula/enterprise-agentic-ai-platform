from collections.abc import Iterator
from importlib.metadata import version

import pytest
from fastapi.testclient import TestClient

from enterprise_agentic_ai_platform.api.app import create_app
from enterprise_agentic_ai_platform.core.config import Settings


@pytest.fixture
def client() -> Iterator[TestClient]:

    settings = Settings(
        environment="testing",
        docs_enabled=True,
        _env_file=None,
    )

    app = create_app(settings)

    with TestClient(app) as test_client:
        yield test_client


def test_liveness(client: TestClient) -> None:

    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness(client: TestClient) -> None:

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_not_ready() -> None:

    app = create_app(Settings(_env_file=None))

    with TestClient(app) as client:
        app.state.ready = False

        response = client.get("/health/ready")

        assert response.status_code == 503
        assert response.json() == {"status": "not_ready"}


def test_platform_info(client: TestClient) -> None:

    response = client.get("/api/v1/info")

    assert response.status_code == 200

    data = response.json()

    assert data["environment"] == "testing"
    assert data["version"] == version("enterprise-agentic-ai-platform")


def test_openapi(client: TestClient) -> None:

    response = client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert "/health/live" in paths
    assert "/health/ready" in paths
    assert "/api/v1/info" in paths


def test_documentation(client: TestClient) -> None:

    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200


def test_unknown_endpoint(client: TestClient) -> None:

    response = client.get("/unknown")

    assert response.status_code == 404


def test_lifespan() -> None:

    app = create_app(Settings(_env_file=None))

    assert app.state.ready is False

    with TestClient(app):
        assert app.state.ready is True

    assert app.state.ready is False


def test_disabled_documentation() -> None:

    settings = Settings(
        docs_enabled=False,
        _env_file=None,
    )

    app = create_app(settings)

    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404
