from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from enterprise_agentic_ai_platform.api.app import create_app
from enterprise_agentic_ai_platform.core.config import Settings
from tests.tokens import headers

HEADERS = headers("tenant-demo")


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(ingestion_data_dir=tmp_path)

    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def endpoint(client: TestClient) -> str:
    response = client.get("/openapi.json")
    assert response.status_code == 200, response.text
    paths = response.json()["paths"]

    for path in ("/api/v1/documents", "/v1/documents"):
        if path in paths and "post" in paths[path]:
            return path

    pytest.fail(f"Document endpoint not registered: {list(paths)}")


def test_upload_and_retrieve_document(
    client: TestClient,
    endpoint: str,
) -> None:
    response = client.post(
        endpoint,
        headers=HEADERS,
        files={
            "file": (
                "report.txt",
                b"Enterprise AI document ingestion.",
                "text/plain",
            )
        },
    )

    assert response.status_code == 201, response.text

    document_id = response.json()["document_id"]

    detail = client.get(
        f"{endpoint}/{document_id}",
        headers=HEADERS,
    )

    assert detail.status_code == 200, detail.text
    assert detail.json()["document_id"] == document_id

    chunks = client.get(
        f"{endpoint}/{document_id}/chunks",
        headers=HEADERS,
    )

    assert chunks.status_code == 200, chunks.text
    assert len(chunks.json()["items"]) > 0
    assert "Enterprise AI document ingestion." in chunks.json()["items"][0]["text"]


def test_duplicate_document(
    client: TestClient,
    endpoint: str,
) -> None:
    files = {
        "file": (
            "duplicate.txt",
            b"Duplicate document content.",
            "text/plain",
        )
    }

    first = client.post(
        endpoint,
        headers=HEADERS,
        files=files,
    )

    assert first.status_code == 201, first.text

    second = client.post(
        endpoint,
        headers=HEADERS,
        files=files,
    )

    assert second.status_code == 200, second.text
    assert second.json()["duplicate"] is True
    assert first.json()["document_id"] == second.json()["document_id"]


def test_document_pagination(
    client: TestClient,
    endpoint: str,
) -> None:
    for index in range(3):
        response = client.post(
            endpoint,
            headers=HEADERS,
            files={
                "file": (
                    f"report-{index}.txt",
                    f"Enterprise AI report {index}".encode(),
                    "text/plain",
                )
            },
        )

        assert response.status_code == 201, response.text

    response = client.get(
        endpoint,
        headers=HEADERS,
        params={"limit": 2, "offset": 0},
    )

    assert response.status_code == 200, response.text
    assert len(response.json()["items"]) == 2

    next_page = client.get(
        endpoint,
        headers=HEADERS,
        params={"limit": 2, "offset": 2},
    )

    assert next_page.status_code == 200, next_page.text
    assert len(next_page.json()["items"]) == 1


def test_tenant_isolation(
    client: TestClient,
    endpoint: str,
) -> None:
    response = client.post(
        endpoint,
        headers=HEADERS,
        files={
            "file": (
                "private.txt",
                b"Tenant private document.",
                "text/plain",
            )
        },
    )

    assert response.status_code == 201, response.text

    document_id = response.json()["document_id"]

    other_tenant = headers("tenant-other")

    detail = client.get(
        f"{endpoint}/{document_id}",
        headers=other_tenant,
    )

    assert detail.status_code == 404

    chunks = client.get(
        f"{endpoint}/{document_id}/chunks",
        headers=other_tenant,
    )

    assert chunks.status_code == 404


def test_invalid_pagination(
    client: TestClient,
    endpoint: str,
) -> None:
    response = client.get(
        endpoint,
        headers=HEADERS,
        params={"limit": 0},
    )

    assert response.status_code == 422


def test_missing_tenant(
    client: TestClient,
    endpoint: str,
) -> None:
    response = client.get(endpoint)

    assert response.status_code == 401
