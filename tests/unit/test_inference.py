import asyncio

import httpx
import pytest

from enterprise_agentic_ai_platform.core.identity import TenantScope
from enterprise_agentic_ai_platform.inference.__main__ import demo_env
from enterprise_agentic_ai_platform.inference.contracts import (
    Completion,
    ConfigurationError,
    DeadlineExceeded,
    InferenceRequest,
    Message,
)
from enterprise_agentic_ai_platform.inference.gateway import InferenceGateway
from enterprise_agentic_ai_platform.inference.routing import (
    Candidate,
    ProviderRegistry,
    load_router,
)

scope = TenantScope("test")
message = Message(role="user", content="private-question")
body = InferenceRequest(profile="balanced", messages=(message,))


def test_configuration() -> None:
    for env in [
        {},
        demo_env() | {"VLLM_BASE_URL": "file:///tmp"},
        demo_env() | {"BACKUP_FAST_MODEL": ""},
    ]:
        with pytest.raises(ConfigurationError):
            load_router(env=env)
    registry = ProviderRegistry()
    with pytest.raises(ConfigurationError):
        registry.lookup("missing")
    provider = load_router(env=demo_env()).resolve("fast")[0].provider
    registry.register("primary", provider)
    with pytest.raises(ConfigurationError):
        registry.register("primary", provider)


@pytest.mark.parametrize("deadline", [True, False])
def test_wall_clock(deadline: bool) -> None:
    gateway = InferenceGateway(
        load_router(
            env=demo_env(),
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200, json={"choices": [{"message": {"content": "answer"}}]}
                )
            ),
        )
    )
    seen = []

    class Slow:
        async def generate(
            self, request: InferenceRequest, model: str, context: TenantScope
        ) -> Completion:
            seen.append(context)
            await asyncio.sleep(1)
            raise AssertionError

    router = gateway.router
    router.routes["balanced"] = (
        Candidate("slow", "demo", Slow()),
        router.resolve("balanced")[1],
    )
    router.policy = router.policy.model_copy(
        update={"deadline_seconds": 0.01} if deadline else {"attempt_seconds": 0.01}
    )
    if deadline:
        with pytest.raises(DeadlineExceeded):
            asyncio.run(gateway.generate(body, scope))
        assert seen == [scope]
    else:
        assert asyncio.run(gateway.generate(body, scope)).fallback_used
        assert seen == [scope, scope]


def test_deadline_during_backoff() -> None:
    calls = []

    def unavailable(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        return httpx.Response(503)

    router = load_router(env=demo_env(), transport=httpx.MockTransport(unavailable))
    router.policy = router.policy.model_copy(
        update={"deadline_seconds": 0.02, "backoff_seconds": 1}
    )
    with pytest.raises(DeadlineExceeded):
        asyncio.run(InferenceGateway(router).generate(body, scope))
    assert calls == ["vllm.invalid"]
