import argparse
import json
import sys
from pathlib import Path

import yaml  # type: ignore[import-untyped]
from pydantic import ValidationError

from ..evaluation.models import MODES
from .contracts import Policy, load, unique_mapping
from .gates import check, read
from .prompts import PromptRegistry
from .registry import ModelRegistry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "list-prompts", "list-models"):
        commands.add_parser(name)
    render = commands.add_parser("render")
    render.add_argument("--id", required=True)
    render.add_argument("--version", required=True)
    render.add_argument("--var", action="append", default=[])
    gate = commands.add_parser("gate", allow_abbrev=False)
    gate.add_argument("--report", type=Path, required=True)
    gate.add_argument("--policy", type=Path, required=True)
    gate.add_argument("--test-mode", action="store_true")
    gate.add_argument("--output", type=Path)
    gate.add_argument("--model-id", help="Intended candidate for native Week 6 report")
    gate.add_argument("--mode", choices=MODES)
    args = parser.parse_args(argv)
    phase = "catalog"
    result: dict[str, object] = {}
    try:
        prompts = PromptRegistry()
        models = ModelRegistry(prompts)
        if args.command == "list-prompts":
            print(json.dumps([p.model_dump() for p in prompts.list()]))
            return 0
        if args.command == "list-models":
            print(json.dumps([m.model_dump() for m in models.list()]))
            return 0
        if args.command == "render":
            phase = "render"
            prompt = prompts.get(args.id, args.version)
            pairs = []
            for item in args.var:
                key, sep, value = item.partition("=")
                if not sep:
                    raise ValueError("Expected name=value")
                pairs.append((key, value))
            print(json.dumps(prompt.render(**unique_mapping(pairs))))
            return 0
        phase = "policy"
        policy = Policy.model_validate(
            load(getattr(args, "policy", Path("configs/llmops/quality_gates.yaml")))
        )
        if models.get(policy.candidate.model_id).prompt != policy.candidate.prompt:
            raise ValueError("Policy prompt differs from model")
        if args.command == "validate":
            print("Valid prompts, models and quality policy")
            return 0
        phase = "report"
        report = read(args.report, models, args.model_id, args.mode)
        result["report"] = report.model_dump()
        reasons = check(report, policy, args.test_mode)
        code = int(bool(reasons))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        yaml.YAMLError,
        OverflowError,
        RecursionError,
    ) as exc:
        if args.command != "gate":
            message = f"Invalid {phase}"
            if phase == "render" and type(exc) is ValueError:
                message = str(exc)
            print(message, file=sys.stderr)
            return 2
        reasons = ["invalid_" + phase]
        if isinstance(exc, ValidationError):
            reasons.extend(
                ".".join(map(str, e["loc"]))
                for e in exc.errors(include_input=False)
                if e["loc"]
            )
        code = 2
    result.update(
        status="FAIL" if code else "PASS",
        reasons=reasons,
        test_mode=args.test_mode,
        deployment_eligible=False,
    )
    output = json.dumps(result, sort_keys=True)
    if args.output:
        try:
            with args.output.open("x", encoding="utf8") as stream:
                print(output, file=stream)
        except OSError:
            print("Cannot create gate output. Use a new path.", file=sys.stderr)
            return 2
    print(output)
    return code


if __name__ == "__main__":
    sys.exit(main())
