"""Run the platform offline with disposable storage and signing material."""

import secrets
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import jwt
from fastapi.testclient import TestClient
from pydantic import SecretStr

from enterprise_agentic_ai_platform.api.app import create_app
from enterprise_agentic_ai_platform.core.config import Settings


def demo(directory: Path) -> None:
    key = secrets.token_hex(32)
    settings = Settings(
        _env_file=None,
        ingestion_data_dir=directory,
        jwt_secret=SecretStr(key),
        retrieval_mode="sparse",
        llm_provider="fake",
        reranker_enabled=False,
    )

    def credentials(tenant: str) -> dict[str, str]:
        token = jwt.encode(
            dict(
                iss=settings.jwt_issuer,
                aud=settings.jwt_audience,
                exp=int(time.time()) + 300,
                sub="user-" + tenant,
                tenant_id=tenant,
            ),
            key,
            algorithm="HS256",
        )
        return {"Authorization": f"Bearer {token}", "X-Tenant-ID": "beta"}

    docs = "/api/v1/documents"
    query = "/api/v1/query"
    with TestClient(create_app(settings)) as client:
        ids = {}
        for tenant in ("alpha", "beta"):
            upload = client.post(
                docs,
                headers=credentials(tenant),
                files={"file": ("note.txt", f"policy {tenant}", "text/plain")},
                data={"tenant_id": "beta"},
            )
            assert upload.status_code == 201
            assert upload.json()["tenant_id"] == tenant
            ids[tenant] = upload.json()["document_id"]
        for tenant, doc in ids.items():
            auth = credentials(tenant)
            listing = client.get(docs, headers=auth).json()["items"]
            assert [item["document_id"] for item in listing] == [doc]
            result = client.post(query, json={"question": "policy"}, headers=auth)
            assert result.status_code == 200
            assert result.json()["answer"] == f"policy {tenant}"
            assert [c["document_id"] for c in result.json()["citations"]] == [doc]
            print(tenant, "retrieved its own policy")
        for suffix in ("", "/chunks"):
            assert (
                client.get(
                    f"{docs}/{ids['beta']}{suffix}", headers=credentials("alpha")
                ).status_code
                == 404
            )
        assert (
            client.get(docs, headers={"Authorization": "Bearer broken"}).status_code
            == 401
        )
        assert (
            client.post(
                query, json={"question": " "}, headers=credentials("alpha")
            ).status_code
            == 422
        )
        print("Cross-tenant reads 404, invalid token 401, blank query 422")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        demo(Path(directory))
