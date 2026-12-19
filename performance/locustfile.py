"""Single-process local benchmarks. Select exactly one workload."""

import os
import re
from typing import Any

from locust import HttpUser, between, events, tag, task
from locust.env import Environment


def configure(environment: Environment, **kwargs: Any) -> None:
    host = environment.host or ""
    match = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost)(?::([0-9]{1,5}))?", host)
    if not match or not 1 <= int(match[1] or 80) <= 65535:
        raise SystemExit("Use a local HTTP host and valid port")
    PlatformUser.host = host.replace("localhost", "127.0.0.1")
    tags = set(
        environment.tags or getattr(environment.parsed_options, "tags", None) or []
    )
    if tags == {"health"}:
        return
    if tags != {"rag"} or os.getenv("PERF_LOCAL_FAKE") != "1":
        raise SystemExit("Select --tags health or confirm local fake RAG setup")
    token = os.getenv("PERF_TEST_TOKEN", "")
    if not re.fullmatch(r"[\w-]+\.[\w-]+\.[\w-]+", token, re.ASCII):
        raise SystemExit("Set PERF_TEST_TOKEN to a test tenant JWT")
    from enterprise_agentic_ai_platform.api.routes.query import QueryRequest

    try:
        body = QueryRequest.model_validate_json(
            os.getenv(
                "PERF_QUERY_JSON",
                '{"question":"What is the test policy?","retrieval_mode":"sparse"}',
            )
        )
    except ValueError:
        raise SystemExit("Invalid PERF_QUERY_JSON for QueryRequest") from None
    PlatformUser.payload = body.model_dump(exclude_unset=True)
    PlatformUser.payload["retrieval_mode"] = body.retrieval_mode or "sparse"
    PlatformUser.auth_headers = {"Authorization": f"Bearer {token}"}


def check_count(environment: Environment, **kwargs: Any) -> None:
    if not environment.stats.total.num_requests:
        print("Benchmark failed. No requests completed.")
        environment.process_exit_code = 1


class PlatformUser(HttpUser):
    wait_time = between(0.5, 1.5)
    payload: dict[str, Any]
    auth_headers: dict[str, str]

    def on_start(self) -> None:
        self.client.trust_env = False
        if not re.fullmatch(r"http://127\.0\.0\.1(:[0-9]+)?", self.client.base_url):
            raise SystemExit("Only loopback is supported")

    @tag("health")
    @task
    def health(self) -> None:
        self.request_checked("GET", "/health/live")

    @tag("rag")
    @task
    def rag(self) -> None:
        self.request_checked(
            "POST", "/api/v1/query", headers=self.auth_headers, json=self.payload
        )

    def request_checked(self, method: str, path: str, **kwargs: Any) -> None:
        with self.client.request(
            method,
            path,
            name=path,
            timeout=10,
            allow_redirects=False,
            catch_response=True,
            **kwargs,
        ) as response:
            if response.status_code != 200:
                response.failure(f"HTTP {response.status_code or 'transport error'}")
                return
            try:
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError
                if method == "GET":
                    if data.get("status") != "alive":
                        raise ValueError
                else:
                    from enterprise_agentic_ai_platform.api.routes.query import (
                        QueryAnswer,
                    )

                    if not {"answer", "citations"} <= data.keys():
                        raise ValueError
                    QueryAnswer.model_validate(data, strict=True)
            except ValueError:
                response.failure("Invalid response JSON or schema")


events.init.add_listener(configure)  # type: ignore[no-untyped-call]
events.quitting.add_listener(check_count)  # type: ignore[no-untyped-call]
