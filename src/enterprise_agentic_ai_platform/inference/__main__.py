import argparse
import asyncio
import json
import os
import sys

import httpx

from ..core.identity import TenantScope
from .contracts import CandidatesExhausted, InferenceError, InferenceRequest, Message
from .gateway import InferenceGateway
from .routing import load_router


def demo_env() -> dict[str, str]:
    env = {}
    for prefix in ("VLLM", "BACKUP"):
        env[f"{prefix}_BASE_URL"] = f"https://{prefix.lower()}.invalid/v1"
        for profile in ("FAST", "BALANCED", "QUALITY"):
            env[f"{prefix}_{profile}_MODEL"] = (
                f"mock-{prefix.lower()}-{profile.lower()}"
            )
    return env


async def simulate(scenario: str) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "vllm.invalid":
            if scenario == "primary-timeout":
                raise httpx.ReadTimeout("simulated")
            if scenario == "primary-503":
                return httpx.Response(503)
        if scenario == "all-fail":
            return httpx.Response(503)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "Simulated response"}}]}
        )

    gateway = InferenceGateway(
        load_router(env=demo_env(), transport=httpx.MockTransport(respond))
    )
    result = await gateway.generate(
        InferenceRequest(
            profile="balanced", messages=(Message(role="user", content="Offline demo"),)
        ),
        TenantScope("demo"),
    )
    print(json.dumps(dict(result.model_dump(), simulated=True)))


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("config-check")
    demo = commands.add_parser("demo")
    demo.add_argument("--test-mode", action="store_true", required=True)
    demo.add_argument(
        "--simulate", choices=["primary-timeout", "primary-503", "all-fail"]
    )
    try:
        args = parser.parse_args()
        if args.command == "config-check":
            configured = any(name in os.environ for name in demo_env())
            load_router(env=os.environ if configured else demo_env())
            print(
                json.dumps(
                    {
                        "valid": True,
                        "scope": "environment" if configured else "template",
                    }
                )
            )
        else:
            asyncio.run(simulate(args.simulate))
    except CandidatesExhausted as error:
        print(
            json.dumps(
                {
                    "error": str(error),
                    "attempt_count": error.attempts,
                    "simulated": True,
                }
            ),
            file=sys.stderr,
        )
        return 1
    except InferenceError as error:
        print(json.dumps({"error": type(error).__name__}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
